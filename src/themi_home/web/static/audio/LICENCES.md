# Built-in loops for the session page (BD5a)

Every loop here is original and dedicated to the public domain under CC0 1.0
(https://creativecommons.org/publicdomain/zero/1.0/). No recording from anywhere else is
in them except the instrument samples named below, played into new music.

- Rain and brown noise are synthesised from code by `tools/make_loops.py` (ffmpeg's noise
  sources).
- Lofi and soft piano (F48a) are composed from a seed by `tools/compose_loops.py` and played
  on sampled instruments:
  - the Versilian Community Sample Library (VCSL), CC0 1.0: the Kawai grand piano, hi-hats
    and snare (https://github.com/sgossner/VCSL);
  - jRhodes3d by Jeff Learman, a 1977 Rhodes Mark I. Its licence makes music made with it
    CC0 ("License for musicians using this to make music: CC0"); the samples themselves are
    CC BY-NC 4.0 and are not included here
    (https://github.com/sfzinstruments/jlearman.jRhodes3d).
  The kick and the bass are synthesised. Nothing imitates a record: no crackle or hiss.

| File | What it is | Licence |
| --- | --- | --- |
| lofi.m4a | Sunday kitchen: lofi in D major at 78 BPM, soft grand chords, a Rhodes hook | CC0 1.0, made for Themi |
| lofi-simmer.m4a | Slow simmer: lofi in A flat minor at 80 BPM, Rhodes chords and hook | CC0 1.0, made for Themi |
| lofi-window.m4a | Window light: lofi in B major at 78 BPM, Rhodes chords, a piano hook | CC0 1.0, made for Themi |
| lofi-supper.m4a | Late supper: lofi in D flat minor at 80 BPM, Rhodes chords and hook | CC0 1.0, made for Themi |
| lofi-bread.m4a | Warm bread: lofi in C major at 82 BPM, Rhodes chords, a piano hook | CC0 1.0, made for Themi |
| rain.m4a | Filtered pink noise that swells like steady rain | CC0 1.0, made for Themi |
| rain-drizzle.m4a | Light, high white-noise rain with a quicker swell | CC0 1.0, made for Themi |
| rain-roof.m4a | Low, heavy pink-noise rain with a slow swell | CC0 1.0, made for Themi |
| soft-piano.m4a | Quiet hour: grand piano in C minor at 71 BPM, broken and rolled chords | CC0 1.0, made for Themi |
| soft-piano-evening.m4a | Evening: grand piano in G major at 67 BPM, from sparse to broken chords | CC0 1.0, made for Themi |
| soft-piano-snowfall.m4a | Snowfall: grand piano in D flat major at 69 BPM | CC0 1.0, made for Themi |
| soft-piano-waltz.m4a | Little waltz: grand piano in F sharp minor, in three | CC0 1.0, made for Themi |
| brown-noise.m4a | Brown noise, low-passed | CC0 1.0, made for Themi |
| brown-noise-hum.m4a | Brown noise, low-passed further into a hum | CC0 1.0, made for Themi |

## Themi's trills (WA4)

The wall's alert sounds in `trills/`, synthesised from code by `tools/make_trills.py` (ffmpeg
alone: a swept sine with a fast vibrato and a little second harmonic; the notes are in
`themi_home/trills.py`). Original, and dedicated to the public domain under CC0 1.0.

| File | What it is | Licence |
| --- | --- | --- |
| trills/ready.m4a | Time to get ready: two soft rising chirps | CC0 1.0, made for Themi |
| trills/five.m4a | Five minutes: three climbing chirps | CC0 1.0, made for Themi |
| trills/go.m4a | Time to go: a full trill twice, then a hop up | CC0 1.0, made for Themi |
| trills/kitchen.m4a | A kitchen timer is up: three falling trills and a pop | CC0 1.0, made for Themi |
| trills/got-it.m4a | We're off or Got it tapped: one tiny chirp | CC0 1.0, made for Themi |
| trills/parcel.m4a | A parcel's at the door (PD4): a rising two-note ta-da | CC0 1.0, made for Themi |

## The stories, read aloud (SY3)

The stories that come with Themi (`themi_home/story_book.py`, written for it), a clip a sentence in
`stories/`, made by `tools/make_story_audio.py` with the Kokoro-82M v1.0 voice model, its `af_heart`
voice (Apache 2.0, https://huggingface.co/hexgrad/Kokoro-82M), run by sherpa-onnx (Apache 2.0,
https://github.com/k2-fsa/sherpa-onnx). The model and the engine aren't included here. It's a
synthetic voice.

| File | What it is | Licence |
| --- | --- | --- |
| stories/*.m4a | The six built-in stories | CC0 1.0, made for Themi |

## The fireworks' pops (NY3)

The New Year's Eve fireworks' quiet pops in `pops/`, synthesised from code by `tools/make_pops.py`
(ffmpeg alone: a low sine that falls and fades, brown noise under it and a little filtered
crackle after). Original, and dedicated to the public domain under CC0 1.0.

| File | What it is | Licence |
| --- | --- | --- |
| pops/pop-1.m4a, pop-2, pop-3 | Fireworks from streets away: a soft low thump and a little crackle | CC0 1.0, made for Themi |
