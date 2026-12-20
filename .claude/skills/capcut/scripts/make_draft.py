"""Build a CapCut draft from a raw video: cut silences, optional SRT captions.

Usage:
  python make_draft.py VIDEO --drafts "<CapCut drafts folder>" --name NAME
         [--srt captions.srt] [--vertical] [--silence-db -35] [--min-silence 0.5]
         [--pad 0.12] [--no-cut] [--replace]

Open CapCut afterwards: the draft appears in the projects list.
"""
import argparse, os, re, subprocess, sys
import pycapcut as cc
from pycapcut import trange, SEC


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                          "-show_entries", "stream=width,height:format=duration",
                          "-of", "default=nw=1", path], capture_output=True, text=True, check=True).stdout
    vals = dict(l.split("=", 1) for l in out.split() if "=" in l)
    return int(vals["width"]), int(vals["height"]), float(vals["duration"])


def detect_speech(path, duration, db, min_sil, pad):
    """Return list of (start, end) seconds of non-silent parts."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
                          f"silencedetect=noise={db}dB:d={min_sil}", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    if len(ends) < len(starts):
        ends.append(duration)
    keep, cur = [], 0.0
    for s, e in zip(starts, ends):
        if s - cur > 0.05:
            keep.append((max(0.0, cur - pad), min(duration, s + pad)))
        cur = e
    if duration - cur > 0.05:
        keep.append((max(0.0, cur - pad), duration))
    # merge overlaps created by padding
    merged = []
    for s, e in keep:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--drafts", required=True, help="CapCut drafts folder (com.lveditor.draft)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--srt")
    ap.add_argument("--vertical", action="store_true", help="1080x1920 canvas")
    ap.add_argument("--silence-db", type=float, default=-35)
    ap.add_argument("--min-silence", type=float, default=0.5)
    ap.add_argument("--pad", type=float, default=0.12)
    ap.add_argument("--no-cut", action="store_true")
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()

    video = os.path.abspath(a.video)
    w, h, dur = probe(video)
    W, H = (1080, 1920) if a.vertical else (w, h)

    parts = [(0.0, dur)] if a.no_cut else detect_speech(video, dur, a.silence_db, a.min_silence, a.pad)
    folder = cc.DraftFolder(a.drafts)
    script = folder.create_draft(a.name, W, H, allow_replace=a.replace)
    script.add_track(cc.TrackType.video)
    mat = cc.VideoMaterial(video)

    t = 0
    for s, e in parts:
        src_start = int(round(s * SEC))
        length = min(int(round((e - s) * SEC)), mat.duration - src_start)
        if length <= 0:
            continue
        script.add_segment(cc.VideoSegment(mat, cc.Timerange(t, length),
                                           source_timerange=cc.Timerange(src_start, length)))
        t += length

    if a.srt:
        script.import_srt(os.path.abspath(a.srt), "captions",
                          text_style=cc.TextStyle(size=8, bold=True, align=1, auto_wrapping=True),
                          clip_settings=cc.ClipSettings(transform_y=-0.6))
    script.save()
    print(f"draft: {os.path.join(a.drafts, a.name)}")
    print(f"segments: {len(parts)}  original: {dur:.1f}s  edited: {t / SEC:.1f}s")
    if a.srt and not a.no_cut:
        print("note: SRT timings follow the ORIGINAL video; transcribe the cut timeline or use --no-cut for exact sync.")


if __name__ == "__main__":
    main()
