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
        versionCode 3
        versionName "2.0"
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
    <uses-permission android:name="android.permission.INTERNET" />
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
# 2. MainActivity.kt (VAD + Timestamps + Offline Speaker + Gemini Text Polish)
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/MainActivity.kt", r"""
package com.example.myanmarasr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.File
import java.io.FileOutputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.*

class MainActivity : AppCompatActivity() {

    private var ortEnv: OrtEnvironment? = null
    private var ortSession: OrtSession? = null
    private var idToToken: Map<Int, String> = emptyMap()

    private lateinit var statusText: TextView
    private lateinit var resultEdit: EditText
    private lateinit var pickBtn: Button
    private lateinit var aiBtn: Button
    private lateinit var keyBtn: Button
    private lateinit var rawTabBtn: Button
    private lateinit var aiTabBtn: Button
    private lateinit var copyBtn: Button
    private lateinit var vadCheck: CheckBox
    private lateinit var speakerCheck: CheckBox
    private lateinit var spaceCheck: CheckBox

    private var rawTranscript: String = ""
    private var aiResultText: String = ""
    private var showingAiTab: Boolean = false

    private val scope = CoroutineScope(Dispatchers.Main + SupervisorJob())
    private val prefsName = "myanmar_asr_prefs"

    private val pickAudioLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) {
            processAudioUri(uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(36, 36, 36, 36)
        }

        val title = TextView(this).apply {
            text = "Myanmar ASR v2.0 (Offline + AI)"
            textSize = 19f
            setPadding(0, 0, 0, 12)
        }

        statusText = TextView(this).apply {
            text = "Model ကို ပြင်ဆင်နေပါသည်..."
            textSize = 13f
            setPadding(0, 0, 0, 12)
        }

        // Row 1: Primary action buttons
        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
        }

        pickBtn = Button(this).apply {
            text = "Recording ရွေးမည်"
            isEnabled = false
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.2f)
            setOnClickListener { pickAudioLauncher.launch("audio/*") }
        }

        aiBtn = Button(this).apply {
            text = "AI စာပြင်/Minutes"
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.2f)
            setOnClickListener { showAiMenu() }
        }

        keyBtn = Button(this).apply {
            text = "Key"
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.6f)
            setOnClickListener { showApiKeyDialog() }
        }

        btnRow.addView(pickBtn)
        btnRow.addView(aiBtn)
        btnRow.addView(keyBtn)

        // Row 2: Option checkboxes
        val optRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, 8, 0, 8)
        }

        vadCheck = CheckBox(this).apply {
            text = "VAD"
            isChecked = true
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        speakerCheck = CheckBox(this).apply {
            text = "Speaker ခွဲ"
            isChecked = true
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.3f)
        }

        spaceCheck = CheckBox(this).apply {
            text = "Space"
            isChecked = false
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        optRow.addView(vadCheck)
        optRow.addView(speakerCheck)
        optRow.addView(spaceCheck)

        // Row 3: View Switcher (Raw vs AI)
        val tabRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, 4, 0, 8)
        }

        rawTabBtn = Button(this).apply {
            text = "မူရင်းစာသား (Offline)"
            textSize = 12f
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { switchTab(false) }
        }

        aiTabBtn = Button(this).apply {
            text = "AI ရလဒ်"
            textSize = 12f
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { switchTab(true) }
        }

        tabRow.addView(rawTabBtn)
        tabRow.addView(aiTabBtn)

        resultEdit = EditText(this).apply {
            hint = "ပြောင်းလဲပြီးသား မြန်မာစာ ဤနေရာတွင် ပေါ်လာပါမည်..."
            gravity = Gravity.TOP or Gravity.START
            minLines = 10
            textSize = 15f
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply {
                setMargins(0, 8, 0, 12)
            }
        }

        copyBtn = Button(this).apply {
            text = "လက်ရှိစာသား Copy ကူးမည်"
            setOnClickListener {
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("Myanmar Text", resultEdit.text.toString()))
                Toast.makeText(this@MainActivity, "Copy ကူးပြီးပါပြီ", Toast.LENGTH_SHORT).show()
            }
        }

        root.addView(title)
        root.addView(statusText)
        root.addView(btnRow)
        root.addView(optRow)
        root.addView(tabRow)
        root.addView(resultEdit)
        root.addView(copyBtn)
        setContentView(root)

        updateTabStyles()
        loadModelAsync()
    }

    private fun switchTab(showAi: Boolean) {
        if (showingAiTab) {
            aiResultText = resultEdit.text.toString()
        } else {
            rawTranscript = resultEdit.text.toString()
        }
        showingAiTab = showAi
        resultEdit.setText(if (showingAiTab) aiResultText else rawTranscript)
        updateTabStyles()
    }

    private fun updateTabStyles() {
        rawTabBtn.alpha = if (!showingAiTab) 1.0f else 0.55f
        aiTabBtn.alpha = if (showingAiTab) 1.0f else 0.55f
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
                statusText.text = "အသင့်ဖြစ်ပါပြီ (Offline သုံးနိုင်ပါသည်)"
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

    private fun formatTime(sec: Double): String {
        val total = maxOf(0, sec.toInt())
        val m = total / 60
        val s = total % 60
        return String.format("%02d:%02d", m, s)
    }

    // =========================================================================
    // Offline Acoustic Speaker Clustering (Pitch + 8-band Spectral Profile + ZCR)
    // =========================================================================
    private class OfflineSpeakerTracker {
        private val centroids = mutableListOf<FloatArray>()
        private val maxSpeakers = 4
        private val simThreshold = 0.90f
        private val bandFreqs = floatArrayOf(150f, 300f, 550f, 900f, 1400f, 2200f, 3400f, 5000f)

        fun assignSpeaker(buf: FloatArray, len: Int): Int {
            val feat = extractFeatures(buf, len) ?: return 1
            if (centroids.isEmpty()) {
                centroids.add(feat)
                return 1
            }

            var bestIdx = 0
            var bestSim = -1f
            for (i in centroids.indices) {
                val sim = cosineSim(feat, centroids[i])
                if (sim > bestSim) {
                    bestSim = sim
                    bestIdx = i
                }
            }

            return if (bestSim >= simThreshold || centroids.size >= maxSpeakers) {
                val c = centroids[bestIdx]
                for (k in c.indices) {
                    c[k] = 0.8f * c[k] + 0.2f * feat[k]
                }
                l2Normalize(c)
                bestIdx + 1
            } else {
                centroids.add(feat)
                centroids.size
            }
        }

        private fun extractFeatures(buf: FloatArray, len: Int): FloatArray? {
            if (len < 1600) return null
            val winSize = 400 // 25ms at 16kHz
            val hop = 800     // sample every 50ms
            val bands = FloatArray(bandFreqs.size)
            var zcrSum = 0f
            var pitchSum = 0f
            var voicedCount = 0
            var frameCount = 0

            var pos = 0
            while (pos + winSize <= len) {
                var energy = 0f
                var zc = 0
                for (i in 0 until winSize) {
                    val v = buf[pos + i]
                    energy += v * v
                    if (i > 0 && ((v >= 0f) != (buf[pos + i - 1] >= 0f))) zc++
                }
                val rms = sqrt(energy / winSize)
                if (rms > 0.01f) {
                    frameCount++
                    zcrSum += zc.toFloat() / winSize

                    // Goertzel band energies
                    for (b in bandFreqs.indices) {
                        val omega = (2.0 * Math.PI * bandFreqs[b] / 16000.0)
                        val coeff = (2.0 * cos(omega)).toFloat()
                        var q1 = 0f
                        var q2 = 0f
                        for (i in 0 until winSize) {
                            val q0 = coeff * q1 - q2 + buf[pos + i]
                            q2 = q1
                            q1 = q0
                        }
                        val power = q1 * q1 + q2 * q2 - q1 * q2 * coeff
                        bands[b] += ln(maxOf(power, 1e-6f))
                    }

                    // Autocorrelation pitch estimate (80Hz - 350Hz -> lag 45..200)
                    var bestLag = -1
                    var bestCorr = 0f
                    for (lag in 45..200 step 2) {
                        var corr = 0f
                        val limit = winSize - lag
                        for (i in 0 until limit step 2) {
                            corr += buf[pos + i] * buf[pos + i + lag]
                        }
                        if (corr > bestCorr) {
                            bestCorr = corr
                            bestLag = lag
                        }
                    }
                    if (bestLag > 0 && bestCorr > energy * 0.15f) {
                        pitchSum += 16000f / bestLag
                        voicedCount++
                    }
                }
                pos += hop
            }

            if (frameCount == 0) return null

            val feat = FloatArray(bandFreqs.size + 2)
            for (b in bandFreqs.indices) {
                feat[b] = bands[b] / frameCount
            }
            feat[bandFreqs.size] = (zcrSum / frameCount) * 20f
            val avgPitch = if (voicedCount > 0) pitchSum / voicedCount else 150f
            feat[bandFreqs.size + 1] = (avgPitch / 100f) * 3.0f
            l2Normalize(feat)
            return feat
        }

        private fun l2Normalize(v: FloatArray) {
            var norm = 0f
            for (x in v) norm += x * x
            norm = sqrt(norm)
            if (norm > 1e-6f) {
                for (i in v.indices) v[i] /= norm
            }
        }

        private fun cosineSim(a: FloatArray, b: FloatArray): Float {
            var dot = 0f
            for (i in a.indices) dot += a[i] * b[i]
            return dot
        }
    }

    // =========================================================================
    // Streaming Decode + VAD + Timestamps + Offline Speaker + ONNX ASR
    // =========================================================================
    private fun processAudioUri(uri: Uri) {
        pickBtn.isEnabled = false
        aiBtn.isEnabled = false
        rawTranscript = ""
        aiResultText = ""
        showingAiTab = false
        updateTabStyles()
        resultEdit.setText("")
        statusText.text = "အသံဖိုင်ကို စတင်ဖတ်နေပါသည်..."

        val useVad = vadCheck.isChecked
        val useSpeaker = speakerCheck.isChecked
        val joinSep = if (spaceCheck.isChecked) " " else ""

        scope.launch {
            try {
                val fullText = StringBuilder()
                val totalSegs = withContext(Dispatchers.IO) {
                    streamDecodeAndTranscribe(uri, useVad, useSpeaker, joinSep) { segIdx, lineText ->
                        if (lineText.isNotEmpty()) {
                            if (fullText.isNotEmpty()) fullText.append("\n\n")
                            fullText.append(lineText)
                            rawTranscript = fullText.toString()
                        }
                        runOnUiThread {
                            if (!showingAiTab) {
                                resultEdit.setText(rawTranscript)
                            }
                            statusText.text = "မြန်မာစာ ပြောင်းနေပါသည်... (အပိုင်း $segIdx ပြီးပါပြီ)"
                        }
                    }
                }
                if (totalSegs == 0) {
                    statusText.text = "အသံမတွေ့ပါ (အသံတိုးလွန်းပါက VAD ကို ဖြုတ်ပြီး ထပ်စမ်းကြည့်ပါ)"
                } else {
                    statusText.text = "ပြောင်းလဲပြီးပါပြီ (စုစုပေါင်း အပိုင်း $totalSegs ခု)"
                }
            } catch (t: Throwable) {
                statusText.text = "အမှားဖြစ်ပေါ်ပါသည်: ${t.javaClass.simpleName}: ${t.message}"
            } finally {
                pickBtn.isEnabled = true
                aiBtn.isEnabled = true
            }
        }
    }

    private fun streamDecodeAndTranscribe(
        uri: Uri,
        useVad: Boolean,
        useSpeaker: Boolean,
        joinSep: String,
        onSegmentDone: (Int, String) -> Unit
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

        val speakerTracker = OfflineSpeakerTracker()
        val maxSegSamples = 20 * 16000
        val segBuf = FloatArray(maxSegSamples)
        var segPos = 0
        var segStartSec = 0.0
        var segCount = 0

        // 50ms frame accumulator for VAD
        val frameSize = 800
        val frameBuf = FloatArray(frameSize)
        var framePos = 0
        val preRollSize = 3200 // 200ms pre-roll
        val preRoll = FloatArray(preRollSize)
        var preRollPos = 0
        var preRollFilled = false

        var inSpeech = !useVad
        var silenceFrames = 0
        var currentTimeSec = 0.0
        var phase = 0.0
        val vadThreshold = 0.008f

        fun flushSegment() {
            if (segPos >= 6400) { // >= 0.4s
                segCount++
                val text = runInference(segBuf, segPos, joinSep)
                if (text.isNotEmpty()) {
                    val ts = formatTime(segStartSec)
                    val line = if (useSpeaker) {
                        val spk = speakerTracker.assignSpeaker(segBuf, segPos)
                        "[$ts] Speaker $spk: $text"
                    } else {
                        "[$ts] $text"
                    }
                    onSegmentDone(segCount, line)
                }
            }
            segPos = 0
            silenceFrames = 0
            if (useVad) {
                inSpeech = false
            } else {
                segStartSec = currentTimeSec
            }
        }

        fun pushFrame(f: FloatArray) {
            var sumSq = 0f
            for (v in f) sumSq += v * v
            val rms = sqrt(sumSq / f.size)

            if (!useVad) {
                if (segPos == 0) segStartSec = currentTimeSec
                val copyLen = minOf(f.size, maxSegSamples - segPos)
                System.arraycopy(f, 0, segBuf, segPos, copyLen)
                segPos += copyLen
                if (segPos >= maxSegSamples) flushSegment()
            } else {
                if (!inSpeech) {
                    if (rms > vadThreshold) {
                        inSpeech = true
                        silenceFrames = 0
                        segStartSec = maxOf(0.0, currentTimeSec - 0.2)
                        // Copy pre-roll
                        val prLen = if (preRollFilled) preRollSize else preRollPos
                        if (prLen > 0) {
                            val startIdx = if (preRollFilled) preRollPos else 0
                            for (i in 0 until prLen) {
                                segBuf[segPos++] = preRoll[(startIdx + i) % preRollSize]
                            }
                        }
                        System.arraycopy(f, 0, segBuf, segPos, f.size)
                        segPos += f.size
                    } else {
                        for (v in f) {
                            preRoll[preRollPos] = v
                            preRollPos = (preRollPos + 1) % preRollSize
                            if (preRollPos == 0) preRollFilled = true
                        }
                    }
                } else {
                    val copyLen = minOf(f.size, maxSegSamples - segPos)
                    System.arraycopy(f, 0, segBuf, segPos, copyLen)
                    segPos += copyLen
                    if (rms > vadThreshold) {
                        silenceFrames = 0
                    } else {
                        silenceFrames++
                    }
                    if (silenceFrames >= 14 || segPos >= maxSegSamples) { // 0.7s silence or 20s max
                        flushSegment()
                    }
                }
            }
            currentTimeSec += 0.05
        }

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
                                frameBuf[framePos++] = sum / channels
                                if (framePos == frameSize) {
                                    pushFrame(frameBuf)
                                    framePos = 0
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

            if (segPos >= 6400) {
                flushSegment()
            }
        } finally {
            try { codec.stop() } catch (_: Throwable) {}
            try { codec.release() } catch (_: Throwable) {}
            try { extractor.release() } catch (_: Throwable) {}
        }
        return segCount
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

    // =========================================================================
    // Hybrid AI Polish & Meeting Minutes (Text-Only via Gemini API)
    // =========================================================================
    private fun getSavedApiKey(): String {
        val prefs = getSharedPreferences(prefsName, Context.MODE_PRIVATE)
        return prefs.getString("gemini_api_key", "")?.trim() ?: ""
    }

    private fun showApiKeyDialog() {
        val input = EditText(this).apply {
            hint = "Gemini API Key (AIza...)"
            inputType = InputType.TYPE_CLASS_TEXT
            setText(getSavedApiKey())
        }
        AlertDialog.Builder(this)
            .setTitle("Gemini API Key ထည့်ရန်")
            .setMessage("AI စာပြင်နှင့် Meeting Minutes အတွက်သာ အသုံးပြုပါမည် (အသံဖိုင် Upload မတင်ပါ၊ စာသားသက်သက်သာ ပို့ပါမည်)။")
            .setView(input)
            .setPositiveButton("သိမ်းမည်") { _, _ ->
                val key = input.text.toString().trim()
                getSharedPreferences(prefsName, Context.MODE_PRIVATE)
                    .edit().putString("gemini_api_key", key).apply()
                Toast.makeText(this, "API Key သိမ်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
            }
            .setNegativeButton("ပယ်ဖျက်မည်", null)
            .show()
    }

    private fun showAiMenu() {
        val currentRaw = if (!showingAiTab) resultEdit.text.toString().trim() else rawTranscript.trim()
        if (currentRaw.isEmpty()) {
            Toast.makeText(this, "အရင်ဆုံး Recording ကို စာပြောင်းပေးပါ", Toast.LENGTH_SHORT).show()
            return
        }
        rawTranscript = currentRaw

        val apiKey = getSavedApiKey()
        if (apiKey.isEmpty()) {
            Toast.makeText(this, "Gemini API Key အရင်ထည့်ပေးပါ", Toast.LENGTH_SHORT).show()
            showApiKeyDialog()
            return
        }

        val options = arrayOf(
            "၁။ စာလုံးပေါင်းနှင့် English စကားလုံး ပြန်ပြင်မည်",
            "၂။ Summary & Meeting Minutes ထုတ်မည်",
            "၃။ နှစ်ခုလုံး လုပ်မည် (စာပြင် + Meeting Minutes)"
        )
        AlertDialog.Builder(this)
            .setTitle("AI လုပ်ဆောင်ချက် ရွေးပါ")
            .setItems(options) { _, which ->
                runGeminiTextTask(apiKey, rawTranscript, which)
            }
            .show()
    }

    private fun runGeminiTextTask(apiKey: String, transcript: String, mode: Int) {
        val prompt = when (mode) {
            0 -> "အောက်ပါ မြန်မာ ASR စာသားကို မူရင်း Timestamps နှင့် Speaker 1, 2 များ မပျက်စေဘဲ (၁) မြန်မာစာလုံးပေါင်း အမှားများ ပြင်ပေးပါ၊ (၂) မြန်မာအသံထွက်ဖြင့် ရေးထားသော English စကားလုံးများ (ဥပမာ - မီတင် -> Meeting, ပရောဂျက် -> Project) ကို English စာလုံးအမှန် ပြန်ပြောင်းပေးပါ။ ပြင်ပြီးသား စာသားကိုသာ ပြန်ထုတ်ပေးပါ:\n\n$transcript"
            1 -> "အောက်ပါ Meeting စာသားကို ဖတ်ပြီး မြန်မာဘာသာဖြင့် သပ်သပ်ရပ်ရပ် (၁) အကျဉ်းချုပ် (Summary)၊ (၂) အဓိက ဆွေးနွေးချက်များ (Key Points)၊ (၃) ဆုံးဖြတ်ချက်များ (Decisions) နှင့် (၄) ဆက်လက်လုပ်ဆောင်ရန်များ (Action Items) ခေါင်းစဉ်ခွဲ၍ Meeting Minutes ထုတ်ပေးပါ:\n\n$transcript"
            else -> "အောက်ပါ မြန်မာ ASR စာသားကို (က) ဦးစွာ မြန်မာဘာသာဖြင့် Summary နှင့် Meeting Minutes (Key Points, Decisions, Action Items) ထုတ်ပေးပါ၊ (ခ) ထို့နောက် အောက်ဘက်တွင် မူရင်း Timestamps/Speaker များအတိုင်း စာလုံးပေါင်းနှင့် English စကားလုံးများ ပြန်ပြင်ထားသော စာသားအပြည့်အစုံကို ဖော်ပြပေးပါ:\n\n$transcript"
        }

        aiBtn.isEnabled = false
        pickBtn.isEnabled = false
        statusText.text = "AI ဖြင့် စာပြင်/Minutes ထုတ်နေပါသည်..."

        scope.launch {
            try {
                val output = withContext(Dispatchers.IO) {
                    callGeminiApi(apiKey, prompt)
                }
                aiResultText = output
                showingAiTab = true
                resultEdit.setText(aiResultText)
                updateTabStyles()
                statusText.text = "AI ရလဒ် ထုတ်ပြီးပါပြီ"
            } catch (t: Throwable) {
                statusText.text = "AI Error: ${t.message}"
            } finally {
                aiBtn.isEnabled = true
                pickBtn.isEnabled = true
            }
        }
    }

    private fun callGeminiApi(apiKey: String, prompt: String): String {
        val url = URL("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=$apiKey")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            setRequestProperty("Content-Type", "application/json; charset=UTF-8")
            connectTimeout = 20000
            readTimeout = 60000
            doOutput = true
        }

        val bodyJson = JSONObject().apply {
            put("contents", JSONArray().apply {
                put(JSONObject().apply {
                    put("parts", JSONArray().apply {
                        put(JSONObject().put("text", prompt))
                    })
                })
            })
        }

        OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { writer ->
            writer.write(bodyJson.toString())
        }

        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val respText = BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
        conn.disconnect()

        if (code !in 200..299) {
            throw RuntimeException("HTTP $code: ${respText.take(180)}")
        }

        val respJson = JSONObject(respText)
        return respJson
            .getJSONArray("candidates")
            .getJSONObject(0)
            .getJSONObject("content")
            .getJSONArray("parts")
            .getJSONObject(0)
            .getString("text")
            .trim()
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
