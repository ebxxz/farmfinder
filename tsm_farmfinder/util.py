def fmt_gold(copper):
    """Formatiert Kupfer als '12g 34s 56c'."""
    if copper is None:
        return "-"
    copper = int(round(copper))
    neg = copper < 0
    copper = abs(copper)
    g, rest = divmod(copper, 10000)
    s, c = divmod(rest, 100)
    if g:
        out = f"{g:,}g {s:02d}s".replace(",", ".")
    elif s:
        out = f"{s}s {c:02d}c"
    else:
        out = f"{c}c"
    return "-" + out if neg else out
