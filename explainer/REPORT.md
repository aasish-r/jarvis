# Explainer video: report

**Length:** 119.6 s at 1920×1080 and 30 fps. H.264 (yuv420p, faststart) with AAC audio, about 3.3 MB. Captions are burned in at 48 px and also saved as `captions.vtt`. No other text is under 36 px.

**Voice:** Kokoro v0.19 (`af_bella`, Apache-2.0), run locally through sherpa-onnx 1.12.40. Nothing went to a hosted service. No music.

**Checked by looking:**
- One still per scene, again after each fix. Fixed: the title overlapping the grid, a muddy see-through Goa preview, Shop→dashed text doubling, Goa lifting over the row above, a stray today cell in scene 11, and serif captions.
- Frames from the final MP4 at each scene's middle and during the moves in scenes 7 and 8.

**Audio:**
- All 48 lines were transcribed locally with Whisper and every one matched.
- Speech onsets in the MP4 line up with caption starts.
- Each clip ends quiet, so no line is cut off.
- Audio and video lengths match.

**Could not check:** I couldn't listen, so warmth and pacing are unverified. Whisper hears "Meera" as "Mira", which fits MEE-ra. "Amma" is only on screen. I didn't test on a real phone.

**Unclear narration:**
- In scene 11, "sees what moves" uses her 29–31 Jan dates, so only Goa lands and January tightens.
- "Dotted" could be read as "free".
- Scene 5 had no picture in the brief, so I invented one.
