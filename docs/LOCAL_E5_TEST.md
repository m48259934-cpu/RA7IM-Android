# Local E5 embedding smoke test

RA7IM uses the pinned `@huggingface/transformers@3.8.1` browser runtime with the already-downloaded `multilingual-e5-small` model.

## Expected model directory

```text
storage/models/multilingual-e5-small/
  config.json
  tokenizer.json
  tokenizer_config.json
  onnx/model_quantized.onnx
```

The Python server exposes this directory under:

```text
/api/models/multilingual-e5-small/<relative-file>
```

The route rejects traversal and symbolic links. The browser runtime is configured to use this local model path and to disable Hugging Face Hub model downloads.

## Smoke test

1. Start the RA7IM Termux server with `python -m assistant.server`.
2. Install/build the updated React frontend and Android app assets.
3. Open RA7IM settings.
4. Choose **اختبار نموذج الذاكرة المحلي**.
5. A successful test reports a 384-dimensional vector and elapsed inference time.

This is only an inference smoke test. It does not yet index conversations or inject semantic search results into chat. Those are separate integration steps.
