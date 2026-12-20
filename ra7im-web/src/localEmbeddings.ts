import { env, pipeline } from '@huggingface/transformers';

type FeatureExtractor = (
  text: string,
  options: { pooling: 'mean'; normalize: true }
) => Promise<{ tolist: () => number[][] }>;

let activeApiBase = '';
let extractorPromise: Promise<FeatureExtractor> | null = null;

function configureLocalRuntime(apiBase: string) {
  const base = apiBase.replace(/\/$/, '');
  if (!base) throw new Error('عنوان خادم RA7IM غير صالح');
  if (activeApiBase !== base) {
    activeApiBase = base;
    extractorPromise = null;
  }

  // The model is served only by the local RA7IM server. Never fall back to Hub downloads.
  env.allowLocalModels = true;
  env.allowRemoteModels = false;
  env.localModelPath = base + '/api/models/';
  env.useBrowserCache = true;
  const wasmBackend = env.backends.onnx.wasm;
  if (!wasmBackend) throw new Error('ONNX Runtime WebAssembly backend is unavailable');
  Object.assign(wasmBackend, {
    wasmPaths: new URL('./ort/', import.meta.url).toString(),
    numThreads: 1
  });
}

async function getExtractor(apiBase: string): Promise<FeatureExtractor> {
  configureLocalRuntime(apiBase);
  if (!extractorPromise) {
    extractorPromise = pipeline(
      'feature-extraction',
      'multilingual-e5-small',
      { dtype: 'q8' }
    ) as unknown as Promise<FeatureExtractor>;
  }
  try {
    return await extractorPromise;
  } catch (error) {
    extractorPromise = null;
    throw error;
  }
}

export async function embedLocalText(
  text: string,
  kind: 'query' | 'passage',
  apiBase: string
): Promise<number[]> {
  const clean = text.trim();
  if (!clean) throw new Error('لا يمكن إنشاء embedding لنص فارغ');
  if (clean.length > 4000) throw new Error('النص أطول من الحد المسموح للذاكرة الدلالية');
  const extractor = await getExtractor(apiBase);
  const output = await extractor(kind + ': ' + clean, {
    pooling: 'mean',
    normalize: true
  });
  const rows = output.tolist();
  const vector = Array.isArray(rows[0]) ? rows[0] : rows as unknown as number[];
  if (!Array.isArray(vector) || vector.length !== 384) {
    throw new Error('أعاد النموذج متجهًا بأبعاد غير متوقعة: ' + String(vector?.length || 0));
  }
  const normalized = vector.map(Number);
  if (normalized.some(value => !Number.isFinite(value))) {
    throw new Error('أعاد النموذج قيم embedding غير صالحة');
  }
  return normalized;
}

export async function testLocalEmbeddingModel(apiBase: string) {
  const started = performance.now();
  const vector = await embedLocalText(
    'اختبار محلي للنموذج متعدد اللغات وفهم اللغة العربية.',
    'query',
    apiBase
  );
  return {
    dimensions: vector.length,
    elapsedMs: Math.round(performance.now() - started),
    preview: vector.slice(0, 4).map(value => value.toFixed(4)).join(', ')
  };
}
