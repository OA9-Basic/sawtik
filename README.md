# صوتك — Sawtik

تفريغ كلام أوفلاين (Speech-to-Text) للعربي والإنجليزي والخلط بينهم، مع لصق تلقائي في أي برنامج، وقارئ صوتي (TTS) اختياري.

كل حاجة بتشتغل على الجهاز: مفيش إنترنت بعد تحميل المودلات، ومفيش صوت بيطلع برّا.

---

## التشغيل السريع

```bat
run.bat
```

أو من التيرمنال:

```bat
.venv\Scripts\python.exe -m app.main
```

أول مرة: افتح **الإعدادات ← المودلات** وحمّل:

| المودل | الحجم | الوظيفة |
|---|---|---|
| Cohere Arabic 07-2026 (Q5_K_M) | 1.77 GB | النص النهائي الأدق للعربي + الخلط مع الإنجليزي |
| Nemotron 3.5 ASR Streaming 0.6B | 751 MB | كتابة لحظية أثناء الكلام |
| VoxLingua107 LangID | 27 MB | كشف اللغة تلقائيًا |
| Silero VAD v6.2 | 2 MB | كشف السكوت والإيقاف الذاتي |
| Whisper large-v3-turbo (اختياري) | 620 MB | احتياطي لـ 100 لغة |

المودلات بتتحمّل على أجزاء (14 اتصال) وممكن تكمّل لو النت قطع.

---

## الاستخدام

- **دوسة سريعة** على `Right Ctrl` → يبدأ التسجيل، دوسة تانية → يوقف ويفرّغ.
- **اضغط واستمر** على `Right Ctrl` → يسجّل طول ما إيدك على الزرار، ويفرّغ أول ما تسيبه.
- النص بيتحط في الـclipboard **ويتلصق تلقائيًا** في البرنامج اللي شغّال.
- لو سبته ساكت في وضع التشغيل المستمر، بيوقف لوحده بعد ~1.4 ثانية سكوت.
- النافذة العائمة بتعرض الكلام لحظيًا أثناء التسجيل (Nemotron).
- بعد ما تسكت: بيشتغل Cohere ويطلع النص النهائي الأدق.

### الأزرار

| الزرار | الوظيفة |
|---|---|
| ● ابدأ الكلام | بدء/إيقاف التسجيل |
| نسخ | نسخ النص للـclipboard |
| 🔊 اسمع | قراءة النص بصوت مصري طبيعي (VoxCPM2)، والإنجليزي بـChatterbox |
| مسح | تفريغ المحرر |
| ⚙ الإعدادات | اللغة، الـhotkey، المودلات، المايك، الصوت |

### أوضاع اللغة

- **تلقائي** — يكتشف اللغة (عربي/إنجليزي) من أول ثانيتين.
- **عربي** — دايمًا عربي (بيفهم الكلمات الإنجليزية اللي وسط الكلام).
- **English** — إنجليزي.
- **عربي + إنجليزي** — يستخدم مودل Cohere بهدف عربي، وده بيكتب الكلمات الإنجليزية بالإنجليزي.

---

## ليه Cohere؟

أعلى دقة على FLEURS `ar_eg` (لهجة مصرية) بين كل المودلات المفتوحة المقاسة:

| المودل | WER | سرعة CPU |
|---|---:|---:|
| **Cohere Arabic 07-2026** | **10.95%** | 4.6× |
| Cohere Transcribe 03-2026 | 13.60% | 4.6× |
| Qwen3-ASR 1.7B | 14.91% | 2.7× |
| Whisper large-v3 | 14.92% | 1.1× |
| Whisper large-v3-turbo | 15.48% | 1.1× |
| Nemotron 3.5 Streaming 0.6B | 15.93% | 11.6× |
| Moonshine base-ar | 24.45% | 11.5× |
| Qwen3-ASR 0.6B | 24.51% | 4.7× |

السرعة مقاسة على Ryzen 7 4750U (أضعف من جهازك). على 9950X المتوقع 2–4× أسرع.

---

## بنية المشروع

```
app/
  main.py          نقطة التشغيل + single instance + selftest
  config.py        الإعدادات ومسار المودلات
  audio.py         تسجيل المايك + VAD trimming
  engines.py       غلاف transcribe.cpp (تحميل/تفريغ/streaming/langid)
  controller.py    state machine: تسجيل ← preview ← نهائي ← لصق
  textproc.py      تنضيف النص العربي/الإنجليزي
  inject.py        clipboard + Ctrl+V + beeps
  hotkey.py        Hotkey (tap + hold)
  tts.py           TTS: VoxCPM2 مصري + Chatterbox + تقسيم النص حسب اللغة
  downloader.py    تحميل مودلات resumable متوازي
  ui/              الواجهة (نافذة، overlay، إعدادات، ثيم)
models/            مودلات GGUF
data/              الإعدادات، السجل، ملفات الاختبار
tests/             pytest
scripts/           bench.py, eval_fleurs.py, dl.py
docs/MODELS.md     قياسات ومقارنات المودلات
docs/TEN_ANALYSIS.md  دراسة TEN Framework وإمكانية الدمج
```

---

## اختبار

```bat
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe -m app.main --selftest
.venv\Scripts\python.exe scripts\bench.py data\testSTT.wav --lang ar
.venv\Scripts\python.exe scripts\eval_fleurs.py models\cohere-transcribe-arabic-07-2026-Q5_K_M.gguf
```

---

## ملاحظات

- **Vulkan:** المودلات بتشتغل CPU افتراضيًا لأنه أسرع وأثبت للـGGUF على كارتك (RX 580 بدون fp16). تقدر تجرب Vulkan من الإعدادات ← المعالج.
- **TTS:** اختياري. الافتراضي صوت مصري طبيعي (VoxCPM2 fine-tune، ~3.5 GB) على `llama-server` محلي (بيحمّل المودل مرة واحدة، بعدها ~2–5 ثواني للجملة)، والإنجليزي بـChatterbox. من الإعدادات ← الصوت: نوع الصوت (راجل / بنت / راوي / مخصص)، السرعة، وحِدّة الصوت. عينات جاهزة في `samples/tts/voices/`.
- **ترخيص الصوت المصري:** CC-BY-NC 4.0 — استخدام شخصي/غير تجاري. للأغراض التجارية استخدم Chatterbox (MIT) أو Piper.
- **الخصوصية:** مفيش أي اتصال شبكة أثناء الاستخدام. التحميل بس أول مرة.
- **الترخيص:** الكود بتاعك، والمودلات: Cohere Apache-2.0، Nemotron OpenMDW-1.1، Whisper MIT، Silero MIT، Chatterbox MIT، VoxCPM2 المصري CC-BY-NC.
