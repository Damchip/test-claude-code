"""Fichiers de mémoire en texte : Intel HEX (.hex) et Motorola S-Record (.s19, .s28, .s37, .mot, .srec).

Ces fichiers ne contiennent pas les octets à la suite comme un .bin : chaque ligne dit à quelle adresse du calculateur
vont ses octets. On en fait une image à plat — les octets rangés de la plus petite adresse à la plus grande, les trous
remplis de FF — et l'on garde l'adresse du premier octet (la « base »), pour passer d'une adresse du calculateur à une
position dans l'image et inversement.
"""
import binascii

IMAGE_MAX = 64 * 1024 * 1024


class ErreurMemoire(ValueError):
    """Fichier illisible (message à montrer tel quel)."""


def est_texte_memoire(contenu):
    """« hex », « srec » ou None : à quoi ressemblent les premières lignes."""
    debut = contenu[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    lignes = [l.strip() for l in debut.split(b"\n")[:8] if l.strip()]
    if not lignes:
        return None

    def hexa(l):
        try:
            return len(l) % 2 == 0 and binascii.unhexlify(l) is not None
        except (binascii.Error, ValueError):
            return False

    if all(l[:1] == b":" and len(l) >= 11 and hexa(l[1:]) for l in lignes[:-1] or lignes):
        return "hex"
    if all(l[:1] in b"Ss" and l[1:2].isdigit() and len(l) >= 10 and hexa(l[2:]) for l in lignes[:-1] or lignes):
        return "srec"
    return None


def _ajouter(segments, adresse, octets):
    if not octets:
        return
    if segments and segments[-1][0] + len(segments[-1][1]) == adresse:
        segments[-1][1].extend(octets)
    else:
        segments.append([adresse, bytearray(octets)])


def _intel(contenu):
    segments, haut = [], 0
    for no, ligne in enumerate(contenu.split(), 1):
        if ligne[:1] != b":":
            if ligne[:1] == b"\x1a":           # fin de fichier DOS
                break
            raise ErreurMemoire(f"Fichier HEX illisible (ligne {no}).")
        try:
            b = binascii.unhexlify(ligne[1:])
        except (binascii.Error, ValueError):
            raise ErreurMemoire(f"Fichier HEX illisible (ligne {no}).")
        if len(b) < 5 or len(b) != b[0] + 5 or sum(b) & 0xFF:
            raise ErreurMemoire(f"Fichier HEX abîmé : la ligne {no} ne correspond pas à sa somme de contrôle.")
        n, adresse, genre = b[0], (b[1] << 8) | b[2], b[3]
        if genre == 0:
            _ajouter(segments, haut + adresse, b[4:4 + n])
        elif genre == 1:
            break
        elif genre == 4 and n == 2:
            haut = ((b[4] << 8) | b[5]) << 16
        elif genre == 2 and n == 2:
            haut = ((b[4] << 8) | b[5]) << 4
    return segments


def _srec(contenu):
    segments = []
    for no, ligne in enumerate(contenu.split(), 1):
        if ligne[:1] not in (b"S", b"s"):
            raise ErreurMemoire(f"Fichier S-Record illisible (ligne {no}).")
        genre = ligne[1:2]
        try:
            b = binascii.unhexlify(ligne[2:])
        except (binascii.Error, ValueError):
            raise ErreurMemoire(f"Fichier S-Record illisible (ligne {no}).")
        if len(b) < 3 or len(b) != b[0] + 1 or (sum(b) & 0xFF) != 0xFF:
            raise ErreurMemoire(f"Fichier S-Record abîmé : la ligne {no} ne correspond pas à sa somme de contrôle.")
        octets_adresse = {b"1": 2, b"2": 3, b"3": 4}.get(genre)
        if octets_adresse:
            adresse = int.from_bytes(b[1:1 + octets_adresse], "big")
            _ajouter(segments, adresse, b[1 + octets_adresse:-1])
    return segments


def segments(contenu):
    """[(adresse, octets)] d'un fichier HEX ou S-Record, fusionnés et triés. Lève ErreurMemoire."""
    genre = est_texte_memoire(contenu)
    if genre is None:
        raise ErreurMemoire("Ce fichier n'est ni un HEX ni un S-Record.")
    bruts = sorted((_intel if genre == "hex" else _srec)(contenu), key=lambda s: s[0])
    out = []
    for adresse, octets in bruts:
        if out and out[-1][0] + len(out[-1][1]) == adresse:
            out[-1][1].extend(octets)
        elif out and adresse < out[-1][0] + len(out[-1][1]):
            raise ErreurMemoire("Fichier de mémoire incohérent : deux lignes écrivent au même endroit.")
        else:
            out.append([adresse, bytearray(octets)])
    if not out:
        raise ErreurMemoire("Ce fichier de mémoire ne contient aucune donnée.")
    return [(a, bytes(o)) for a, o in out]


def image(contenu, autour=None):
    """Image à plat d'un fichier HEX ou S-Record : (base, octets). Les trous sont remplis de FF.

    autour : (adresse mini, adresse maxi) à couvrir quand le fichier s'étale trop pour tenir d'un bloc (un morceau de
    RAM à l'autre bout de la mémoire, par exemple) : on ne garde alors que les segments qui touchent cette plage."""
    segs = segments(contenu)
    if segs[-1][0] + len(segs[-1][1]) - segs[0][0] > IMAGE_MAX:
        if autour:
            segs = [s for s in segs if s[0] <= autour[1] and s[0] + len(s[1]) > autour[0]]
        else:                                  # le plus gros paquet de segments rapprochés
            paquets = [[segs[0]]]
            for s in segs[1:]:
                precedent = paquets[-1][-1]
                if s[0] - (precedent[0] + len(precedent[1])) <= 1 << 20:
                    paquets[-1].append(s)
                else:
                    paquets.append([s])
            segs = max(paquets, key=lambda p: sum(len(s[1]) for s in p))
        if not segs or segs[-1][0] + len(segs[-1][1]) - segs[0][0] > IMAGE_MAX:
            raise ErreurMemoire("Ce fichier de mémoire s'étale sur plus de 64 Mo : il ne peut pas être mis à plat.")
    base = segs[0][0]
    out = bytearray(b"\xff" * (segs[-1][0] + len(segs[-1][1]) - base))
    for adresse, octets in segs:
        out[adresse - base:adresse - base + len(octets)] = octets
    return base, bytes(out)


def ecrire_hex(segs, largeur=32):
    """Fichier Intel HEX des segments [(adresse, octets)] : lignes de 32 octets, adresses étendues sur 32 bits."""
    lignes, haut = [], None
    for base, donnees in segs:
        o = 0
        while o < len(donnees):
            adresse = base + o
            if adresse >> 16 != haut:
                haut = adresse >> 16
                b = bytes([2, 0, 0, 4, (haut >> 8) & 255, haut & 255])
                lignes.append(":" + b.hex().upper() + f"{-sum(b) & 255:02X}")
            n = min(largeur, len(donnees) - o, 0x10000 - (adresse & 0xFFFF))     # une ligne ne franchit pas 64 Ko
            b = bytes([n, (adresse >> 8) & 255, adresse & 255, 0]) + donnees[o:o + n]
            lignes.append(":" + b.hex().upper() + f"{-sum(b) & 255:02X}")
            o += n
    return ("\r\n".join(lignes + [":00000001FF"]) + "\r\n").encode("ascii")


def ecrire_srec(segs, largeur=32):
    """Fichier Motorola S-Record des segments [(adresse, octets)] : lignes S3 (adresses sur 32 bits)."""
    lignes = ["S0030000FC"]
    for base, donnees in segs:
        for o in range(0, len(donnees), largeur):
            morceau = donnees[o:o + largeur]
            b = bytes([len(morceau) + 5]) + (base + o).to_bytes(4, "big") + morceau
            lignes.append("S3" + b.hex().upper() + f"{~sum(b) & 255:02X}")
    return ("\r\n".join(lignes + ["S70500000000FA"]) + "\r\n").encode("ascii")
