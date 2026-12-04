# Optional presenter overlay

Only use a real person's photo when the user explicitly requests a presenter and is authorized to use that photo. Collect the image, selected voice, placement and style (bottom cutout, circular badge or full-frame cameo). An incidental reference image is not a presenter request. Before paid work verify `ffmpeg`, `ffprobe`, Python `numpy` and `PIL` (if required by the matte workflow), and the configured image/video endpoints. Stop if a required operation is unavailable.

Generate a clean, uniformly green background version of the photo using `scripts/generate_stills.py`, preserving the person's appearance. Inspect it. Generate one 10-second talking clip per planned block using `scripts/render_pipeline.py`, with that prepared image as the reference and the exact block narration as spoken dialogue. For a full block start with a concise line and measure the actual speech: it must finish within the assembly window. Rewrite a failing line and retry within the normal three-attempt limit; never speed up speech. Inspect the first result and check each talking clip's words and timing. If voice cloning/revoicing is configured, apply it consistently; otherwise keep the talking clip's clean audio and do not also generate separate narration for the same block.

For each clip, check and remove a frozen opening with the prepared reference image, then composite it on the matching background clip:

```bash
bash "$SKILL_DIR/scripts/trim_static_head.sh" talk.mp4 talk_trimmed.mp4 presenter_reference.png
bash "$SKILL_DIR/scripts/presenter_composite.sh" background.mp4 talk_trimmed.mp4 presenter_block.mp4 --style cutout --pos br
```

A frozen clip, failed matte, missing extracted voice or failed QC receipt blocks delivery. Review the person's identity, the key, lip sync, and legibility. Use the script's extracted `_voice.wav` with its matching composite for assembly. If requested, also assemble a clean version without the overlay using the same voice takes. Do not claim identity or lip-sync verification from a technical receipt alone.
