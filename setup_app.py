import os
import json
import shutil
import subprocess

def write_file(path, content):
    if os.path.dirname(path): os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")

# 1. Create Android Project Gradle & Manifest Files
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
        versionCode 1
        versionName "1.0"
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
    aaptOptions {
        noCompress "ptl"
    }
}

dependencies {
    implementation 'androidx.core:core-ktx:1.12.0'
    implementation 'androidx.appcompat:appcompat:1.6.1'
    implementation 'com.google.android.material:material:1.11.0'
    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3'
    implementation 'org.pytorch:pytorch_android_lite:2.1.0'
}
""")

write_file("app/src/main/AndroidManifest.xml", """
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />
    <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />

    <application
        android:allowBackup="true"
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

# 2. Create MainActivity.kt (Offline Audio Decoder + PyTorch Lite ASR)
write_file("app/src/main/java/com/example/myanmarasr/MainActivity.kt", """
package com.example.myanmarasr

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
import org.pytorch.IValue
import org.pytorch.LiteModuleLoader
import org.pytorch.Module
import org.pytorch.Tensor
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

class MainActivity : AppCompatActivity() {

    private var module: Module? = null
    private var idToToken: Map<Int, String> = emptyMap()
    private var blankId: Int = 0

    private lateinit var statusText: TextView
    private lateinit var resultEdit: EditText
    private lateinit var pickBtn: Button
    private lateinit var copyBtn: Button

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
            setPadding(0, 0, 0, 24)
        }

        statusText = TextView(this).apply {
            text = "Model ကို ပြင်ဆင်နေပါသည်..."
            textSize = 14f
            setPadding(0, 0, 0, 24)
        }

        pickBtn = Button(this).apply {
            text = "Recording ဖိုင် ရွေးမည်"
            isEnabled = false
            setOnClickListener {
                pickAudioLauncher.launch("audio/*")
            }
        }

        resultEdit = EditText(this).apply {
            hint = "ပြောင်းလဲပြီးသား မြန်မာစာ ဤနေရာတွင် ပေါ်လာပါမည်..."
            gravity = Gravity.TOP or Gravity.START
            minLines = 10
            textSize = 16f
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply {
                setMargins(0, 24, 0, 24)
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
        root.addView(resultEdit)
        root.addView(copyBtn)
        setContentView(root)

        loadModelAsync()
    }

    private fun loadModelAsync() {
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val modelPath = assetFilePath(this@MainActivity, "model.ptl")
                    module = LiteModuleLoader.load(modelPath)
                    loadVocab()
                }
                statusText.text = "အသင့်ဖြစ်ပါပြီ (Offline သုံးနိုင်ပါသည်)"
                pickBtn.isEnabled = true
            } catch (e: Exception) {
                statusText.text = "Model ဖွင့်မရပါ: ${e.message}"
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
            val id = json.getInt(token)
            map[id] = token
            if (token == "<pad>" || token == "<blank>" || token == "[PAD]") {
                blankId = id
            }
        }
        idToToken = map
    }

    private fun processAudioUri(uri: Uri) {
        pickBtn.isEnabled = false
        statusText.text = "အသံဖိုင်ကို မြန်မာစာ ပြောင်းနေပါသည်..."
        scope.launch {
            try {
                val text = withContext(Dispatchers.IO) {
                    val pcm16k = decodeAudioTo16kMono(uri)
                    runInference(pcm16k)
                }
                resultEdit.setText(text)
                statusText.text = "ပြောင်းလဲပြီးပါပြီ"
            } catch (e: Exception) {
                statusText.text = "အမှားဖြစ်ပေါ်ပါသည်: ${e.message}"
            } finally {
                pickBtn.isEnabled = true
            }
        }
    }

    private fun runInference(samples: FloatArray): String {
        val mod = module ?: throw IllegalStateException("Model not loaded")
        val inputTensor = Tensor.fromBlob(samples, longArrayOf(1L, samples.size.toLong()))
        val outputTensor = mod.forward(IValue.from(inputTensor)).toTensor()
        val shape = outputTensor.shape() // [1, timeSteps, vocabSize]
        val logits = outputTensor.dataAsFloatArray

        val timeSteps = shape[1].toInt()
        val vocabSize = shape[2].toInt()

        val sb = StringBuilder()
        var prevId = -1

        for (t in 0 until timeSteps) {
            var maxIdx = 0
            var maxVal = logits[t * vocabSize]
            for (v in 1 until vocabSize) {
                val score = logits[t * vocabSize + v]
                if (score > maxVal) {
                    maxVal = score
                    maxIdx = v
                }
            }
            if (maxIdx != blankId && maxIdx != prevId) {
                val tok = idToToken[maxIdx] ?: ""
                if (tok != "<s>" && tok != "</s>" && tok != "<unk>") {
                    sb.append(tok.replace("|", " ").replace("▁", " "))
                }
            }
            prevId = maxIdx
        }
        return sb.toString().trim()
    }

    private fun decodeAudioTo16kMono(uri: Uri): FloatArray {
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
            throw IllegalArgumentException("Audio track မတွေ့ပါ")
        }

        extractor.selectTrack(audioTrackIndex)
        val mime = format.getString(MediaFormat.KEY_MIME)!!
        val srcSampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
        val channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)

        val codec = MediaCodec.createDecoderByType(mime)
        codec.configure(format, null, null, 0)
        codec.start()

        val pcmOut = ByteArrayOutputStream()
        val info = MediaCodec.BufferInfo()
        var isEOS = false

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
            if (outIdx >= 0) {
                val outBuf = codec.getOutputBuffer(outIdx)!!
                val chunk = ByteArray(info.size)
                outBuf.get(chunk)
                outBuf.clear()
                pcmOut.write(chunk)
                codec.releaseOutputBuffer(outIdx, false)
                if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                    break
                }
            }
        }

        codec.stop()
        codec.release()
        extractor.release()

        val rawBytes = pcmOut.toByteArray()
        val shortBuf = ByteBuffer.wrap(rawBytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        val totalShorts = shortBuf.limit()
        val frameCount = totalShorts / channels

        val mono = FloatArray(frameCount)
        for (i in 0 until frameCount) {
            var sum = 0f
            for (c in 0 until channels) {
                sum += shortBuf.get(i * channels + c) / 32768.0f
            }
            mono[i] = sum / channels
        }

        if (srcSampleRate == 16000) return mono

        val targetLen = (mono.size.toLong() * 16000L / srcSampleRate).toInt()
        val resampled = FloatArray(targetLen)
        val ratio = srcSampleRate.toDouble() / 16000.0
        for (i in 0 until targetLen) {
            val srcPos = i * ratio
            val idx0 = srcPos.toInt()
            val idx1 = minOf(idx0 + 1, mono.size - 1)
            val frac = (srcPos - idx0).toFloat()
            resampled[i] = mono[idx0] * (1f - frac) + mono[idx1] * frac
        }
        return resampled
    }

    private fun assetFilePath(context: Context, assetName: String): String {
        val file = File(context.filesDir, assetName)
        if (file.exists() && file.length() > 0) return file.absolutePath
        context.assets.open(assetName).use { input ->
            FileOutputStream(file).use { output ->
                val buffer = ByteArray(4 * 1024)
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
    }
}
""")

# 3. Download and Export freococo/myanmar_asr to PyTorch Mobile (.ptl) + vocab.json
def prepare_model():
    os.makedirs("app/src/main/assets", exist_ok=True)
    subprocess.run(["git", "clone", "https://huggingface.co/freococo/myanmar_asr", "hf_model"], check=True)
    print("Files in hf_model:", os.listdir("hf_model"))

    import torch
    from torch.utils.mobile_optimizer import optimize_for_mobile

    if os.path.exists("hf_model/config.json"):
        from transformers import AutoModelForCTC, AutoProcessor
        model = AutoModelForCTC.from_pretrained("hf_model")
        model.eval()

        class Wrapper(torch.nn.Module):
            def __init__(self, m):
                super().__init__()
                self.m = m
            def forward(self, wav):
                return self.m(wav).logits

        wrapper = Wrapper(model)
        dummy = torch.randn(1, 16000)
        traced = torch.jit.trace(wrapper, dummy)
        opt = optimize_for_mobile(traced)
        opt._save_for_lite_interpreter("app/src/main/assets/model.ptl")

        proc = AutoProcessor.from_pretrained("hf_model")
        vocab = proc.tokenizer.get_vocab()
        with open("app/src/main/assets/vocab.json", "w", encoding="utf-8") as f:
            json.dump(vocab, f, ensure_ascii=False)
    else:
        # Custom repo structure: inspect transcribe.py
        with open("hf_model/transcribe.py", "r", encoding="utf-8") as f:
            print("=== transcribe.py ===")
            print(f.read())
        raise RuntimeError("Custom model structure detected; check logs for transcribe.py")

if __name__ == "__main__":
    prepare_model()
