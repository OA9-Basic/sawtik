# دراسة TEN Framework وإمكانية دمجه في «صوتك»

> تاريخ الدراسة: 2026-12-05 — نسخة المستودع `b6c356c` (2026-12-04)
> المصدر: https://github.com/TEN-framework/ten-framework

## 1. الخلاصة السريعة

TEN إطار ممتاز لبناء **مساعد صوتي محادثي في الوقت الحقيقي** (زيار/ويب/موبايل)،
لكنه **مش البديل الصح** لتطبيق تفريغ/إملاء سطح مكتب زي «صوتك». السبب مش الجودة،
السبب إن الاتنين بيحلّوا مشكلتين مختلفين:

| | «صوتك» (الحالي) | TEN Framework |
|---|---|---|
| نوع المشكلة | إملاء لمرة واحدة → نص → لصق | محادثة مستمرة ثنائية الاتجاه |
| المدخل | مايك النظام + hotkey | WebRTC (Agora) أو WebSocket من متصفح |
| المخرج | clipboard + paste في أي برنامج | صوت راجع للمستخدم + tool calls |
| العملية | عملية Python واحدة داخل التطبيق | Go API server + worker process لكل جلسة |
| الاعتماديات | PySide6 + transcribe.cpp + llama.cpp | Python 3.10 + Go + Node + C++ runtime |
| الترخيص | كودك | Apache-2.0 **+ شروط Agora إضافية** |
| الحجم وقت التشغيل | ~10 MB كود + مودلات | runtime + عشرات الإضافات + متصفح |

**التوصية:** مندمجش TEN جوه «صوتك». الأفضل ناخد منه الأفكار والمكوّنات المفيدة
(VAD، turn detection، نمط الإضافات)، ولو عايز مساعد محادثي حقيقي نعمله **خدمة
منفصلة** بتستخدم نفس محركات «صوتك» المحلية.

## 2. ما هو TEN فعليًا

TEN = **runtime** + **نظام إضافات (extensions)** + **رسوم بيانية (graphs)**:

```
Client (Browser/Mobile)
      │  WebRTC (Agora) / WebSocket
      ▼
Go API server (8080)  ──spawn──►  Worker process (جلسة واحدة)
                                    ┌─────┐   ┌─────┐   ┌─────┐
                                    │ ASR │──►│ LLM │──►│ TTS │
                                    └─────┘   └─────┘   └─────┘
                                         audio_frame / data / cmd
```

- **الـruntime** مكتوب C/C++ (168 ألف سطر C/Rust في `core/src`) مع addon loaders
  لـ Python وNode.js وGo، فالإضافة تقدر تكون بأي لغة.
- **الإضافات** بتتواصل برسائل مصنّفة: `audio_frame` (PCM 16-bit mono)، `data`
  (زي `asr_result`)، `cmd` (أوامر تحكم).
- **الـgraph** بيتعرّف في `property.json`: مين بيبعت إيه لمين. مثال حقيقي من
  `voice-assistant`:
  `agora_rtc → streamid_adapter → stt → main_control → llm → tts → agora_rtc`.
- **كل جلسة = worker process منفصل** بيتبني من الـgraph، وبيتقفل لما الجلسة تخلص.
- فيه **114 إضافة** جاهزة في المستودع (`ai_agents/agents/ten_packages/extension`)
  وكلها بتتحمّل من الـcloud store عن طريق `tman` وقت التثبيت.

### الأنظمة المساعدة
- `ten_runtime_python` / `ten_runtime_go` — bindings.
- `ten_ai_base` — كلاسات أساس موحّدة: `AsyncASRBaseExtension`,
  `AsyncTTS2BaseExtension`, `AsyncLLMBaseExtension`, `AsyncLLMToolBaseExtension`.
- `tman` — مدير الحزم (زي npm لـTEN): `tman install app transcriber_demo`.
- `tman designer` — محرر رسوم بيانية مرئي على بورت 49483.

## 3. التشغيل على Windows — الواقع

مدعوم رسميًا (Windows x64) لكن بشروط:

| المطلوب | الحالة عندك |
|---|---|
| Python **3.10 حصريًا** | عندك 3.14 و3.12 (الـvenv الحالي 3.12) ❌ |
| Go 1.20+ و`CGO_ENABLED=1` | Go مش متثبت ❌ |
| MinGW GCC | موجود (MSYS2 16.2.0) ✅ |
| Node.js 18+ | موجود (v26) ✅ |
| `tman` | مش متثبت ❌ |
| Docker (للتطوير الافتراضي) | غير مؤكد |
| مفاتيح Agora + مزوّد ASR/TTS سحابي | مش موجودة ❌ |

يعني الدمج = تثبيت toolchain جديد كامل + بيئة Python 3.10 منفصلة عن `.venv`
الحالي، ثم بناء runtime وإضافات لكل تطبيق (`tman run build`).

## 4. هل ينفع «محلي بالكامل»؟

ينفع، لكن **مش جاهز من أول مرة** — الأمثلة الافتراضية كلها سحابية
(Agora + Deepgram + OpenAI + ElevenLabs). الجزء المحلي موجود لكنه محتاج تركيب:

| الطبقة | إضافة محلية موجودة | ملاحظة |
|---|---|---|
| VAD | `ten_vad_python` | مودل TEN VAD محلي (~ثانية) |
| ASR | `whisper_stt_python` | faster-whisper محلي، CPU/GPU |
| ASR (بديل) | إضافة مخصصة | لازم نلفّ `transcribe.cpp`/Cohere بـ`AsyncASRBaseExtension` |
| LLM | `ollama_python` (مثال) أو `openai_llm2_python` بـ`base_url` | `base_url` ينفع يوجّه لـOllama/llama-server — دي نقطة الربط المهمة |
| TTS | `qwen3_tts_python` (torch محلي)، `vibevoice_tts_websocket_python` (سيرفر محلي) | ثقيلة، ومش مصرية |
| TTS (الحل العملي) | `openai_tts2_python` + `params.base_url` | **يقدر يكلّم `llama-server` بتاعنا مباشرة** (OpenAI-compatible `/v1/audio/speech`) |

**أهم اكتشاف للدمج:** `openai_tts2_python` بيقرأ `params.base_url` ويبني
`{base_url}/audio/speech`. الـ`llama-server` اللي شغّالينه للصوت المصري
openai-compatible، يعني TEN يقدر يستخدم صوت VoxCPM2 المصري **من غير ما نكتب
إضافة TTS**. نفس الفكرة للـLLM عبر `openai_llm2_python`.

لكن **مافيش إضافة التقاط مايك سطح مكتب** (WASAPI). الإدخال في TEN بييجي من:
- Agora RTC (سحابة Agora، ومفتاح App ID)، أو
- متصفح `getUserMedia` → WebSocket (`web_audio_control_go`) في `transcriber_demo`.

يعني أي دمج حقيقي ه يحتاج إما واجهة ويب، أو إضافة C++ نكتبها للمايك.

## 5. الترخيص — أخطر نقطة

`LICENSE` في جذر TEN مش Apache خالص. Apache-2.0 **+ شروط إضافية**:

> 1. You may not (i) host the TEN Framework or the Derivative Works on any End
>    User devices, including but not limited to any mobile terminal devices or
>    (ii) Deploy the TEN Framework in a way that competes with Agora's offerings…

بالعربي:

- **استخدام شخصي على جهازك:** مقبول (البند 2 بيسمح بـ"solely for your benefit").
- **نشر التطبيق لباقي الناس كبرنامج سطح مكتب:** البند 1 بيمنع "host on End User
  devices" — وده بالظبط اللي بيعمله أي installer. **مخاطرة قانونية.**
- `ten-vad` لوحده أخف (شرط المنافسة بس، من غير بند الأجهزة)، لكنه برضه مش
  ترخيص مفتوح نظيف 100%.

«صوتك» حاليًا كوده كله ليك، ومودلاته تراخيصها واضحة (Cohere Apache-2.0،
Chatterbox MIT، VoxCPM2 المصري CC-BY-NC). إدخال TEN هيخلي التوزيع أعقد.

## 6. الأداء والتعقيد مقارنة بالحالي

الحالي تم قياسه على الجهاز: `max_gap 74.8ms`, `p95 20.4ms`، عملية واحدة،
بدون IPC بين مكوّنات الصوت.

TEN هيضيف:
- worker process لكل جلسة (بدء ~1s+، والـgraph بيتبني كل مرة)،
- مرور كل فريم صوت عبر C++ runtime + Python extension + IPC،
- Python 3.10 منفصل عن 3.12 بتاعنا (نسختين مودلات/مكتبات)،
- Go server + (اختياري) متصفح/Next.js للواجهة.

مش كارثة، لكنه **زيادة تعقيد كبيرة مقابل صفر ميزة جديدة للإملاء**. الميزة
الحقيقية الوحيدة هي المحادثة المستمرة وbarge-in.

## 7. خيارات الدمج (مرتبة حسب المنطق)

### الخيار A — صفر دمج (الموصى به)
نسيب «صوتك» زي ما هو. ناخد من TEN **أفكار** بس:
- endpointing/turn detection أدق من مؤقت الصمت الحالي،
- barge-in لو أضفنا وضع محادثة،
- فصل واجهات STT/TTS (زي `AsyncASRBaseExtension`) عشان نضيف مزوّدين بسهولة.

التكلفة: أيام قليلة. المخاطرة: صفر. الترخيص: نظيف.

### الخيار B — «وضع المساعد» كخدمة منفصلة (لو عايز محادثة)
TEN app مستقل على نفس الجهاز، graph محلي:
`mic → ten_vad → whisper_stt → openai_llm2(base_url=Ollama) → openai_tts2(base_url=llama-server)`.
«صوتك» يفضل للإملاء. الاتنين بيتشاركوا المودلات/السيرفرات المحلية.
التكلفة: 1–2 أسبوع (toolchain + graph + إضافة مايك + واجهة).
المخاطرة: ترخيص لو هتنشر، وتعقيد تشغيل.

### الخيار C — استبدال قلب «صوتك» بـTEN
مش منطقي: هتخسر hotkey/paste/clipboard/خفة، وتكسب runtime ثقيل.
التكلفة: 3–4 أسابيع + إعادة كتابة الواجهة كويب أو إضافة C++ للمايك.

## 8. لو قررنا نمشي في B — خطة تنفيذ مقترحة

1. تثبيت Python 3.10 وGo و`tman` (winget) في بيئة معزولة.
2. `tman create app` → graph محلي، وتثبيت `ten_vad_python`, `whisper_stt_python`,
   `openai_llm2_python`, `openai_tts2_python`.
3. توصيل `openai_tts2` بـ`llama-server` بتاع «صوتك» (نفس المودل المصري).
4. إضافة مايك سطح مكتب: إما WebSocket من المتصفح (أسرع)، أو إضافة C++/Python
   صغيرة تقرأ من sounddevice وتبعت `pcm_frame`.
5. واجهة: نبدأ بـ`tman run start` + صفحة ويب محلية، وبعدها نفكر في غلاف سطح مكتب.
6. قياس: زمن أول توكن، زمن الرد، استهلاك RAM مقارنة بـ«صوتك».

## 9. قرار

- **الآن:** «صوتك» يفضل مستقل. مفيش دمج كود.
- **لو الهدف محادثة صوتية حقيقية:** الخيار B كخدمة منفصلة، وبعد موافقة صريحة
  على نقطة الترخيص والتوزيع.
- **مكسب سريع من TEN:** فكرة `base_url` للـTTS (خلاص مدعومة عندنا)، وتحسين
  الـendpointing بفكرة turn detection.

## 10. مراجع داخل مستودع TEN

- `docs/ai/L1/02_architecture.md` — الإضافات والـgraphs والنقل.
- `docs/ai/L1/01_setup.md` — Docker، المنافذ، دورة التشغيل.
- `docs/getting-started/quick-start.md` — Windows/tman/Python 3.10.
- `packages/example_apps/transcriber_demo/` — أقرب مثال لتفريغ صوت.
- `ai_agents/agents/examples/voice-assistant/tenapp/property.json` — graph سحابي مرجعي.
- `ai_agents/agents/ten_packages/extension/whisper_stt_python/` — ASR محلي.
- `ai_agents/agents/ten_packages/extension/openai_tts2_python/` — TTS بـ`base_url`.
- `LICENSE` (الجذر) — شروط Agora.
