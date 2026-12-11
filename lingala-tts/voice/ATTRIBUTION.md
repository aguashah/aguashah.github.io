# Attribution

The Lala Lingala voice is built from the following works. Show the short credit in the app (e.g. Settings → About → Voice credits) and ship this file, or link to it, with the model.

**Short in-app credit (suggested):**
> Lingala voice © contributors, CC BY-SA 4.0. Built on BibleTTS / open.bible (Biblica), Coqui TTS, Google WAXAL (Digital Umuganda), AfriVoice (Digital Umuganda) and Google FLEURS.

## Datasets

- **BibleTTS (Lingala)** — Meyer, J., Adelani, D. I., Casanova, E., Öktem, A., Whitenack, D., et al. (2022). *BibleTTS: a large, high-fidelity, multilingual, and uniquely African speech corpus.* Interspeech 2022. Original audio and text by **Biblica**, available at https://open.bible. Distributed at https://www.openslr.org/129/ under **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/). *Changes: resampled to 22.05 kHz, loudness-normalized, silence-trimmed, filtered, verse numbers removed from text.*
- **WAXAL — Lingala ASR** — Google et al. (2026). *WAXAL: A Large-Scale Multilingual African Language Speech Corpus.* arXiv:2602.02734. Lingala data collected by **Digital Umuganda**. https://huggingface.co/datasets/google/WaxalNLP — **CC BY-SA 4.0**. *Changes: as above.*
- **AfriVoice — Lingala** — **Digital Umuganda**. https://huggingface.co/datasets/DigitalUmuganda/Afrivoice — **CC BY 4.0**. *Changes: as above.*
- **FLEURS — ln_cd** — Conneau, A., et al. (2022). *FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech.* https://huggingface.co/datasets/google/fleurs — **CC BY 4.0**. *Changes: as above.*

## Models and code

- **Coqui `tts_models/lin/openbible/vits`** — VITS checkpoint by Coqui, trained on open.bible (Biblica) Lingala, **CC BY-SA 4.0**. Used as the initialization of the Lala VITS voice.
- **coqui-tts** (Idiap fork of Coqui TTS) — https://github.com/idiap/coqui-ai-TTS — **MPL-2.0**.
- **Qwen3-TTS-12Hz-0.6B-Base** and **Qwen3-TTS-Tokenizer-12Hz** — Alibaba Qwen team — **Apache-2.0** (experiment 5c). `scripts/third_party/qwen3_tts_dataset.py` is vendored unchanged from https://github.com/QwenLM/Qwen3-TTS (Apache-2.0).
- **Evaluation / filtering tools (not shipped):** `keystats/w2v-bert-2.0-lingala` (Apache-2.0), `noirlab/whisper-large-v3-lingala-asr` (Apache-2.0), SpeechBrain ECAPA `speechbrain/spkrec-ecapa-voxceleb` (Apache-2.0).

## License of the resulting voice

Because BibleTTS, the Coqui openbible checkpoint and WAXAL-Lingala are CC BY-SA 4.0, the **trained voice weights are released under CC BY-SA 4.0**. See LICENSES.md for what that means for the app.
