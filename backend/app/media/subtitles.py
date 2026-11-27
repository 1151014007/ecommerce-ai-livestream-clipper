from app.features.clips.service import relative_cues


def stamp(ms, separator=","):
    hours, rest = divmod(max(0, ms), 3600000)
    minutes, rest = divmod(rest, 60000)
    seconds, millis = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{millis:03}"


def subtitles(doc):
    cues = relative_cues(doc)
    srt = (
        "\n\n".join(
            f"{i + 1}\n{stamp(c['start_ms'])} --> {stamp(c['end_ms'])}\n{c['text'].replace(chr(13), '').replace(chr(0), '')}"
            for i, c in enumerate(cues)
        )
        + "\n"
    )
    vtt = (
        "WEBVTT\n\n"
        + "\n\n".join(
            f"{stamp(c['start_ms'], '.')} --> {stamp(c['end_ms'], '.')}\n{c['text'].replace(chr(13), '').replace(chr(0), '')}"
            for c in cues
        )
        + "\n"
    )
    return srt, vtt


def ass(doc, width, height, font_name="sans-serif"):
    # User text is plain text, never an ASS override or FFmpeg filter expression.
    def text(value):
        return (
            value.replace("\\", "＼")
            .replace("{", "｛")
            .replace("}", "｝")
            .replace("\r", "")
            .replace("\n", r"\N")
            .replace("\x00", "")
        )

    def time(ms):
        return stamp(ms // 10 * 10, ".")[:-1]

    size = max(12, round(height * 0.035))
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{size},&H00FFFFFF,&H00FFFFFF,&H00333333,&H80000000,0,0,0,0,100,100,0,0,1,1,0,2,12,12,{max(12, round(height * 0.055))},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return (
        header
        + "\n".join(
            f"Dialogue: 0,{time(c['start_ms'])},{time(c['end_ms'])},Default,,0,0,0,,{text(c['text'])}"
            for c in relative_cues(doc)
        )
        + "\n"
    )
