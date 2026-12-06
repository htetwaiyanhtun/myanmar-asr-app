import inspect
import json
import math
import os
import shutil
import subprocess
import sys

def write_file(path, content):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")

# ==============================================================================
# 1. Android Project Files
# ==============================================================================
write_file("settings.gradle", """
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "MyanmarASR"
include ':app'
""")

write_file("build.gradle", """
plugins {
    id 'com.android.application' version '8.2.2' apply false
    id 'org.jetbrains.kotlin.android' version '1.9.22' apply false
}
""")

write_file("gradle.properties", """
org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8
android.useAndroidX=true
kotlin.code.style=official
""")

write_file("app/build.gradle", """
plugins {
    id 'com.android.application'
    id 'org.jetbrains.kotlin.android'
}

android {
    namespace 'com.example.myanmarasr'
    compileSdk 34

    defaultConfig {
        applicationId "com.example.myanmarasr"
        minSdk 24
        targetSdk 34
        versionCode 2
        versionName "1.1"
    }

    buildTypes {
        release {
            minifyEnabled false
        }
    }
    compileOptions {
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = '17'
    }
    androidResources {
        noCompress += "onnx"
    }
}

dependencies {
    implementation 'androidx.core:core-ktx:1.12.0'
    implementation 'androidx.appcompat:appcompat:1.6.1'
    implementation 'com.google.android.material:material:1.11.0'
    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3'
    implementation 'com.microsoft.onnxruntime:onnxruntime-android:1.19.2'
}
""")

write_file("app/src/main/AndroidManifest.xml", """
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />
    <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />

    <application
        android:allowBackup="true"
        android:largeHeap="true"
        android:label="Myanmar ASR"
        android:supportsRtl="true"
        android:theme="@style/Theme.MaterialComponents.Light.DarkActionBar">
        <activity
            android:name=".MainActivity"
            android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
""")

# ==============================================================================
# 2. MainActivity.kt (Low-Memory Streaming Decoder + ONNX Runtime ASR)
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/MainActivity.kt", """
package com.example.myanmarasr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer

class MainActivity : AppCompatActivity() {

    private var ortEnv: OrtEnvironment? = null
    private var ortSession: OrtSession? = null
    private var idToToken: Map<Int, String> = emptyMap()

    private lateinit var statusText: TextView
    private lateinit var resultEdit: EditText
    private lateinit var pickBtn: Button
    private lateinit var copyBtn: Button
    private lateinit var spaceCheck: CheckBox

    private val scope = CoroutineScope(Dispatchers.Main + SupervisorJob())

    private val pickAudioLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) {
            processAudioUri(uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 48, 48, 48)
        }

        val title = TextView(this).apply {
            text = "Myanmar Recording to Text (Offline)"
            textSize = 20f
            setPadding(0, 0, 0, 16)
        }

        statusText = TextView(this).apply {
            text = "Model ကို ပြင်ဆင်နေပါသည်..."
            textSize = 14f
            setPadding(0, 0, 0, 16)
        }

        pickBtn = Button(this).apply {
            text = "Recording ဖိုင် ရွေးမည်"
            isEnabled = false
            setOnClickListener {
                pickAudioLauncher.launch("audio/*")
            }
        }

        spaceCheck = CheckBox(this).apply {
            text = "စာလုံးများကြား Space ခြားမည်"
            isChecked = false
            setPadding(0, 12, 0, 12)
        }

        resultEdit = EditText(this).apply {
            hint = "ပြောင်းလဲပြီးသား မြန်မာစာ ဤနေရာတွင် ပေါ်လာပါမည်..."
            gravity = Gravity.TOP or Gravity.START
            minLines = 10
            textSize = 16f
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply {
                setMargins(0, 12, 0, 16)
            }
        }

        copyBtn = Button(this).apply {
            text = "စာသား Copy ကူးမည်"
            setOnClickListener {
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("Myanmar Text", resultEdit.text.toString()))
                Toast.makeText(this@MainActivity, "Copy ကူးပြီးပါပြီ", Toast.LENGTH_SHORT).show()
            }
        }

        root.addView(title)
        root.addView(statusText)
        root.addView(pickBtn)
        root.addView(spaceCheck)
        root.addView(resultEdit)
        root.addView(copyBtn)
        setContentView(root)

        loadModelAsync()
    }

    private fun loadModelAsync() {
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val modelPath = assetFilePath(this@MainActivity, "model.onnx")
                    ortEnv = OrtEnvironment.getEnvironment()
                    val opts = OrtSession.SessionOptions()
                    opts.setIntraOpNumThreads(4)
                    ortSession = ortEnv!!.createSession(modelPath, opts)
                    loadVocab()
                }
                statusText.text = "အသင့်ဖြစ်ပါပြီ (အင်တာနက်မလိုဘဲ Offline သုံးနိုင်ပါသည်)"
                pickBtn.isEnabled = true
            } catch (t: Throwable) {
                statusText.text = "Model ဖွင့်မရပါ: ${t.message}"
            }
        }
    }

    private fun loadVocab() {
        val jsonStr = assets.open("vocab.json").bufferedReader().use { it.readText() }
        val json = JSONObject(jsonStr)
        val map = mutableMapOf<Int, String>()
        val keys = json.keys()
        while (keys.hasNext()) {
            val token = keys.next()
            map[json.getInt(token)] = token
        }
        idToToken = map
    }

    private fun processAudioUri(uri: Uri) {
        pickBtn.isEnabled = false
        resultEdit.setText("")
        statusText.text = "အသံဖိုင်ကို စတင်ဖတ်နေပါသည်..."
        val joinSep = if (spaceCheck.isChecked) " " else ""

        scope.launch {
            try {
                val fullText = StringBuilder()
                val totalChunks = withContext(Dispatchers.IO) {
                    streamDecodeAndTranscribe(uri, joinSep) { chunkIdx, chunkText ->
                        if (chunkText.isNotEmpty()) {
                            if (fullText.isNotEmpty()) fullText.append(" ")
                            fullText.append(chunkText)
                        }
                        runOnUiThread {
                            resultEdit.setText(fullText.toString())
                            statusText.text = "မြန်မာစာ ပြောင်းနေပါသည်... (အပိုင်း $chunkIdx ပြီးပါပြီ)"
                        }
                    }
                }
                if (totalChunks == 0) {
                    statusText.text = "အသံဖိုင် အလွန်တိုနေပါသည် သို့မဟုတ် အသံမပါဝင်ပါ"
                } else {
                    statusText.text = "ပြောင်းလဲပြီးပါပြီ (စုစုပေါင်း အပိုင်း $totalChunks ခု)"
                }
            } catch (t: Throwable) {
                statusText.text = "အမှားဖြစ်ပေါ်ပါသည်: ${t.javaClass.simpleName}: ${t.message}"
            } finally {
                pickBtn.isEnabled = true
            }
        }
    }

    private fun streamDecodeAndTranscribe(
        uri: Uri,
        joinSep: String,
        onChunkDone: (Int, String) -> Unit
    ): Int {
        val extractor = MediaExtractor()
        extractor.setDataSource(this, uri, null)

        var audioTrackIndex = -1
        var format: MediaFormat? = null
        for (i in 0 until extractor.trackCount) {
            val f = extractor.getTrackFormat(i)
            val mime = f.getString(MediaFormat.KEY_MIME) ?: ""
            if (mime.startsWith("audio/")) {
                audioTrackIndex = i
                format = f
                break
            }
        }
        if (audioTrackIndex == -1 || format == null) {
            extractor.release()
            throw IllegalArgumentException("Audio track မတွေ့ပါ")
        }

        extractor.selectTrack(audioTrackIndex)
        val mime = format.getString(MediaFormat.KEY_MIME)!!
        var srcSampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
        var channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)

        val codec = MediaCodec.createDecoderByType(mime)
        codec.configure(format, null, null, 0)
        codec.start()

        // 20-second rolling buffer at 16kHz (~1.28 MB RAM only)
        val chunkBuf = FloatArray(20 * 16000)
        var chunkPos = 0
        var chunkCount = 0
        var phase = 0.0

        val info = MediaCodec.BufferInfo()
        var isEOS = false
        var emptyEosLoops = 0

        try {
            while (true) {
                if (!isEOS) {
                    val inIdx = codec.dequeueInputBuffer(10000)
                    if (inIdx >= 0) {
                        val inBuf = codec.getInputBuffer(inIdx)!!
                        val sampleSize = extractor.readSampleData(inBuf, 0)
                        if (sampleSize < 0) {
                            codec.queueInputBuffer(inIdx, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            isEOS = true
                        } else {
                            codec.queueInputBuffer(inIdx, 0, sampleSize, extractor.sampleTime, 0)
                            extractor.advance()
                        }
                    }
                }

                val outIdx = codec.dequeueOutputBuffer(info, 10000)
                if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    val newFmt = codec.outputFormat
                    if (newFmt.containsKey(MediaFormat.KEY_SAMPLE_RATE)) {
                        srcSampleRate = newFmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                    }
                    if (newFmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) {
                        channels = newFmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                    }
                } else if (outIdx >= 0) {
                    emptyEosLoops = 0
                    if (info.size > 0) {
                        val outBuf = codec.getOutputBuffer(outIdx)!!
                        outBuf.position(info.offset)
                        outBuf.limit(info.offset + info.size)
                        val rawBytes = ByteArray(info.size)
                        outBuf.get(rawBytes)

                        val shortBuf = ByteBuffer.wrap(rawBytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
                        val frameCount = shortBuf.limit() / maxOf(channels, 1)

                        if (frameCount > 0) {
                            val step = srcSampleRate.toDouble() / 16000.0
                            var pos = phase
                            while (pos < frameCount) {
                                val idx = pos.toInt()
                                var sum = 0f
                                val base = idx * channels
                                for (c in 0 until channels) {
                                    sum += shortBuf.get(base + c) / 32768.0f
                                }
                                chunkBuf[chunkPos++] = sum / channels
                                if (chunkPos == chunkBuf.size) {
                                    chunkCount++
                                    val text = runInference(chunkBuf, chunkPos, joinSep)
                                    onChunkDone(chunkCount, text)
                                    chunkPos = 0
                                }
                                pos += step
                            }
                            phase = pos - frameCount
                        }
                    }
                    codec.releaseOutputBuffer(outIdx, false)
                    if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                        break
                    }
                } else if (isEOS) {
                    emptyEosLoops++
                    if (emptyEosLoops > 300) break
                }
            }

            if (chunkPos >= 4000) {
                chunkCount++
                val text = runInference(chunkBuf, chunkPos, joinSep)
                onChunkDone(chunkCount, text)
            }
        } finally {
            try { codec.stop() } catch (_: Throwable) {}
            try { codec.release() } catch (_: Throwable) {}
            try { extractor.release() } catch (_: Throwable) {}
        }
        return chunkCount
    }

    private fun runInference(buf: FloatArray, length: Int, joinSep: String): String {
        val env = ortEnv ?: throw IllegalStateException("ORT Env not ready")
        val session = ortSession ?: throw IllegalStateException("Model not loaded")
        val samples = if (length == buf.size) buf else buf.copyOf(length)

        val inputTensor = OnnxTensor.createTensor(
            env,
            FloatBuffer.wrap(samples),
            longArrayOf(1L, samples.size.toLong())
        )
        val results = session.run(mapOf("wav" to inputTensor))
        try {
            val outArray = results[0].value as Array<LongArray>
            val ids = outArray[0]

            val tokens = mutableListOf<String>()
            var prev = -1L
            for (id in ids) {
                if (id != prev && id != 0L && id != 1L) {
                    val tok = idToToken[id.toInt()]
                    if (!tok.isNullOrEmpty()) {
                        tokens.add(tok)
                    }
                }
                prev = id
            }
            return tokens.joinToString(joinSep)
        } finally {
            results.close()
            inputTensor.close()
        }
    }

    private fun assetFilePath(context: Context, assetName: String): String {
        val file = File(context.filesDir, assetName)
        if (file.exists() && file.length() > 0) return file.absolutePath
        context.assets.open(assetName).use { input ->
            FileOutputStream(file).use { output ->
                val buffer = ByteArray(8 * 1024)
                var read: Int
                while (input.read(buffer).also { read = it } != -1) {
                    output.write(buffer, 0, read)
                }
                output.flush()
            }
        }
        return file.absolutePath
    }

    override fun onDestroy() {
        super.onDestroy()
        scope.cancel()
        ortSession?.close()
    }
}
""")

# ==============================================================================
# 3. Export freococo/myanmar_asr to Pure ONNX (Mel + CMVN + Conformer + Argmax)
# ==============================================================================
def prepare_model():
    import numpy as np
    import onnxruntime as ort
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    import torchaudio

    os.makedirs("app/src/main/assets", exist_ok=True)
    if not os.path.exists("hf_model"):
        subprocess.run(["git", "clone", "https://huggingface.co/freococo/myanmar_asr", "hf_model"], check=True)

    sys.path.insert(0, os.path.abspath("hf_model"))
    from model import load_model

    with open("hf_model/vocab.json", encoding="utf-8") as f:
        vocab = json.load(f)
    with open("hf_model/cmvn.json", encoding="utf-8") as f:
        cmvn = json.load(f)

    shutil.copy("hf_model/vocab.json", "app/src/main/assets/vocab.json")

    orig = load_model("hf_model/model.safetensors", vocab_size=len(vocab), device="cpu")
    orig.eval()

    mel_ref = torchaudio.transforms.MelSpectrogram(
        sample_rate=16000, n_fft=400, win_length=400, hop_length=160, n_mels=80
    )
    mel_fb = mel_ref.mel_scale.fb.clone().float()

    n_fft = 400
    n_freqs = n_fft // 2 + 1
    window = torch.hann_window(n_fft, periodic=True).float()
    k = torch.arange(n_freqs, dtype=torch.float32).unsqueeze(1)
    n = torch.arange(n_fft, dtype=torch.float32).unsqueeze(0)
    angles = 2.0 * math.pi * k * n / n_fft
    cos_w = (torch.cos(angles) * window.unsqueeze(0)).unsqueeze(1)
    sin_w = (-torch.sin(angles) * window.unsqueeze(0)).unsqueeze(1)

    class OnnxRoPE(nn.Module):
        def __init__(self, inv_freq, max_len=2048):
            super().__init__()
            t = torch.arange(max_len, dtype=torch.float32)
            freqs = torch.outer(t, inv_freq.float())
            emb = torch.cat([freqs, freqs], dim=-1)
            self.register_buffer("cos_c", emb.cos()[None, None, :, :])
            self.register_buffer("sin_c", emb.sin()[None, None, :, :])

        def forward(self, q, k):
            T = q.shape[2]
            cos = self.cos_c[:, :, :T, :]
            sin = self.sin_c[:, :, :T, :]
            q1, q2 = q.chunk(2, dim=-1)
            k1, k2 = k.chunk(2, dim=-1)
            q_rot = torch.cat([-q2, q1], dim=-1)
            k_rot = torch.cat([-k2, k1], dim=-1)
            return q * cos + q_rot * sin, k * cos + k_rot * sin

    class OnnxAttention(nn.Module):
        def __init__(self, src_attn):
            super().__init__()
            self.n_heads = src_attn.n_heads
            self.head_dim = src_attn.head_dim
            self.scale = 1.0 / math.sqrt(self.head_dim)
            self.qkv = src_attn.qkv
            self.out = src_attn.out
            self.rope = OnnxRoPE(src_attn.rope.inv_freq)

        def forward(self, x):
            B, T, D = x.shape
            qkv = self.qkv(x).reshape(B, T, 3, self.n_heads, self.head_dim)
            q, k, v = qkv.unbind(dim=2)
            q = q.transpose(1, 2)
            k = k.transpose(1, 2)
            v = v.transpose(1, 2)
            q, k = self.rope(q, k)
            attn = torch.matmul(q, k.transpose(-2, -1)) * self.scale
            attn = F.softmax(attn, dim=-1)
            out = torch.matmul(attn, v).transpose(1, 2).reshape(B, T, D)
            return self.out(out)

    class OnnxConformerBlock(nn.Module):
        def __init__(self, src_blk):
            super().__init__()
            self.ff1 = src_blk.ff1
            self.ff2 = src_blk.ff2
            self.norm_ff1 = src_blk.norm_ff1
            self.norm_ff2 = src_blk.norm_ff2
            self.norm_attn = src_blk.norm_attn
            self.norm_conv = src_blk.norm_conv
            self.norm_out = src_blk.norm_out
            self.attn = OnnxAttention(src_blk.attn)
            self.conv = src_blk.conv

        def forward(self, x):
            x = x + 0.5 * self.ff1(self.norm_ff1(x))
            x = x + self.attn(self.norm_attn(x))
            x = x + self.conv(self.norm_conv(x))
            x = x + 0.5 * self.ff2(self.norm_ff2(x))
            return self.norm_out(x)

    class ExportableMyanmarASR(nn.Module):
        def __init__(self, src_model):
            super().__init__()
            self.register_buffer("cos_w", cos_w)
            self.register_buffer("sin_w", sin_w)
            self.register_buffer("mel_fb", mel_fb)
            self.register_buffer("cmvn_mean", torch.tensor(cmvn["mean"], dtype=torch.float32))
            self.register_buffer("cmvn_std", torch.tensor(cmvn["std"], dtype=torch.float32))
            self.frontend = src_model.frontend
            self.blocks = nn.ModuleList([OnnxConformerBlock(b) for b in src_model.blocks])
            self.enc_norm = src_model.enc_norm
            self.ctc_fc = src_model.ctc_fc

        def forward(self, wav):
            w = F.pad(wav.unsqueeze(1), (200, 200), mode="reflect")
            real = F.conv1d(w, self.cos_w, stride=160)
            imag = F.conv1d(w, self.sin_w, stride=160)
            spec = real * real + imag * imag
            mel = torch.matmul(spec.transpose(1, 2), self.mel_fb)
            mel = torch.log(torch.clamp(mel, min=1e-5))
            mel = (mel - self.cmvn_mean) / (self.cmvn_std + 1e-9)

            x = self.frontend(mel)
            for blk in self.blocks:
                x = blk(x)
            x = self.enc_norm(x)
            logits = self.ctc_fc(x)
            return torch.argmax(logits, dim=-1)

    export_model = ExportableMyanmarASR(orig).eval()

    dummy = torch.randn(1, 32000, dtype=torch.float32)
    onnx_path = "app/src/main/assets/model.onnx"
    export_kwargs = dict(
        input_names=["wav"],
        output_names=["token_ids"],
        dynamic_axes={"wav": {1: "audio_len"}, "token_ids": {1: "out_len"}},
        opset_version=14,
    )
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        export_kwargs["dynamo"] = False

    torch.onnx.export(export_model, dummy, onnx_path, **export_kwargs)
    print(f"Exported ONNX model: {os.path.getsize(onnx_path) / (1024*1024):.2f} MB")

    sess = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
    for length in [16000, 48000]:
        test_in = np.random.randn(1, length).astype(np.float32)
        out = sess.run(None, {"wav": test_in})[0]
        print(f"ORT check len={length} -> out shape={out.shape}")

if __name__ == "__main__":
    prepare_model()
