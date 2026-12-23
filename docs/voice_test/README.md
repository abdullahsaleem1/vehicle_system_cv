# Voice complaint test (NFR-14)

The report asks for at least 85% word accuracy on Pakistani English and Urdu. `manifest.csv` has 20 Urdu and 10 English
sentences to record. The result does not count until real people have recorded them.

1. Have an Urdu speaker check the sentences first. Claude wrote them. If a sentence is read differently, change the
   `reference` text to what was actually said, or the score will be wrong.
2. Record each sentence with a phone, one file per sentence, named as in the `file` column. Any of m4a, mp3, wav and
   ogg works; change the name in the manifest if the ending differs.
3. Share the sentences between at least 5 people, men and women, and make some recordings outdoors near traffic.
4. Put the recordings and a copy of `manifest.csv` in one folder, for example `demo/voice_eval/team`. Git ignores that
   folder: a voice is personal data, so do not commit recordings.
5. Run, on a computer that can reach Hugging Face the first time (it downloads the speech model):

       yolo_env\Scripts\python.exe services\api\scripts\eval_voice.py demo\voice_eval\team --tag team

The result, per language, goes to `docs/report/results/voice_team.json`. If Urdu is under 85%, try a larger model with
`IVVSP_WHISPER_MODEL=medium` or `large-v3` and report which model was used.
