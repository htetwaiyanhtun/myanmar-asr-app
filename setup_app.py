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
# 1. Android Project Files & Vector App Icon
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
        versionCode 5
        versionName "4.0"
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

write_file("app/src/main/res/drawable/ic_app_icon.xml", """
<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <path
        android:fillColor="#2563EB"
        android:pathData="M24,8 L84,8 C92.8,8 100,15.2 100,24 L100,84 C100,92.8 92.8,100 84,100 L24,100 C15.2,100 8,92.8 8,84 L8,24 C8,15.2 15.2,8 24,8 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M54,28 C48.5,28 44,32.5 44,38 L44,54 C44,59.5 48.5,64 54,64 C59.5,64 64,59.5 64,54 L64,38 C64,32.5 59.5,28 54,28 Z" />
    <path
        android:strokeColor="#FFFFFF"
        android:strokeWidth="5"
        android:strokeLineCap="round"
        android:fillColor="#00000000"
        android:pathData="M36,54 C36,64 44,72 54,72 C64,72 72,64 72,54" />
    <path
        android:strokeColor="#FFFFFF"
        android:strokeWidth="5"
        android:strokeLineCap="round"
        android:pathData="M54,72 L54,82 M44,82 L64,82" />
</vector>
""")

write_file("app/src/main/AndroidManifest.xml", """
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC" />
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />
    <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />
    <uses-permission android:name="android.permission.READ_MEDIA_VIDEO" />

    <application
        android:allowBackup="true"
        android:largeHeap="true"
        android:icon="@drawable/ic_app_icon"
        android:roundIcon="@drawable/ic_app_icon"
        android:label="Myanmar ASR"
        android:supportsRtl="true"
        android:theme="@style/Theme.MaterialComponents.DayNight.NoActionBar">
        <activity
            android:name=".MainActivity"
            android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
        <service
            android:name=".TranscriptionService"
            android:exported="false"
            android:foregroundServiceType="dataSync" />
    </application>
</manifest>
""")

# ==============================================================================
# 2. SpeakerTracker.kt
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/SpeakerTracker.kt", r'''
package com.example.myanmarasr

import kotlin.math.*

class SpeakerTracker {
    private data class VoiceProfile(
        val spec: FloatArray,
        var pitchSemi: Float,
        var centroidNorm: Float
    )

    private val profiles = mutableListOf<VoiceProfile>()
    private val maxSpeakers = 6
    private val distThreshold = 0.38f
    private val bandFreqs = floatArrayOf(150f, 300f, 500f, 800f, 1250f, 2000f, 3200f, 4800f)

    fun assignSpeaker(buf: FloatArray, len: Int): Int {
        val feat = extractProfile(buf, len) ?: return 1
        if (profiles.isEmpty()) {
            profiles.add(feat)
            return 1
        }

        var bestIdx = 0
        var bestDist = Float.MAX_VALUE
        for (i in profiles.indices) {
            val d = distance(feat, profiles[i])
            if (d < bestDist) {
                bestDist = d
                bestIdx = i
            }
        }

        return if (bestDist <= distThreshold || profiles.size >= maxSpeakers) {
            val p = profiles[bestIdx]
            for (k in p.spec.indices) {
                p.spec[k] = 0.85f * p.spec[k] + 0.15f * feat.spec[k]
            }
            l2Normalize(p.spec)
            p.pitchSemi = 0.85f * p.pitchSemi + 0.15f * feat.pitchSemi
            p.centroidNorm = 0.85f * p.centroidNorm + 0.15f * feat.centroidNorm
            bestIdx + 1
        } else {
            profiles.add(feat)
            profiles.size
        }
    }

    private fun distance(a: VoiceProfile, b: VoiceProfile): Float {
        var dot = 0f
        for (i in a.spec.indices) dot += a.spec[i] * b.spec[i]
        val specDist = 1f - dot.coerceIn(-1f, 1f)
        val pitchDist = abs(a.pitchSemi - b.pitchSemi) / 5.5f
        val centDist = abs(a.centroidNorm - b.centroidNorm)
        return 0.45f * specDist + 0.45f * pitchDist + 0.10f * centDist
    }

    private fun extractProfile(buf: FloatArray, len: Int): VoiceProfile? {
        if (len < 1600) return null
        val winSize = 400
        val hop = 800
        val bands = FloatArray(bandFreqs.size)
        val pitches = mutableListOf<Float>()
        var centSum = 0f
        var frameCount = 0

        var pos = 0
        while (pos + winSize <= len) {
            var energy = 0f
            for (i in 0 until winSize) {
                val v = buf[pos + i]
                energy += v * v
            }
            val rms = sqrt(energy / winSize)
            if (rms > 0.012f) {
                frameCount++
                var powerSum = 0f
                var weightedFreq = 0f
                for (b in bandFreqs.indices) {
                    val omega = 2.0 * Math.PI * bandFreqs[b] / 16000.0
                    val coeff = (2.0 * cos(omega)).toFloat()
                    var q1 = 0f
                    var q2 = 0f
                    for (i in 0 until winSize) {
                        val q0 = coeff * q1 - q2 + buf[pos + i]
                        q2 = q1
                        q1 = q0
                    }
                    val power = maxOf(q1 * q1 + q2 * q2 - q1 * q2 * coeff, 1e-6f)
                    bands[b] += ln(power)
                    val mag = sqrt(power)
                    powerSum += mag
                    weightedFreq += mag * bandFreqs[b]
                }
                if (powerSum > 1e-6f) {
                    centSum += weightedFreq / powerSum
                }

                var bestLag = -1
                var bestCorr = 0f
                for (lag in 44..213 step 2) {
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
                if (bestLag > 0 && bestCorr > energy * 0.22f) {
                    pitches.add(16000f / bestLag)
                }
            }
            pos += hop
        }

        if (frameCount == 0) return null

        var meanBand = 0f
        for (b in bands.indices) {
            bands[b] = bands[b] / frameCount.toFloat()
            meanBand += bands[b]
        }
        meanBand /= bands.size.toFloat()
        for (b in bands.indices) {
            bands[b] -= meanBand
        }
        l2Normalize(bands)

        val medianPitch = if (pitches.isNotEmpty()) {
            pitches.sort()
            pitches[pitches.size / 2]
        } else {
            150f
        }
        val pitchSemi = (12.0 * ln(medianPitch / 150.0) / ln(2.0)).toFloat()
        val centroidNorm = (centSum / frameCount.toFloat()) / 2000f

        return VoiceProfile(bands, pitchSemi, centroidNorm)
    }

    private fun l2Normalize(v: FloatArray) {
        var norm = 0f
        for (x in v) norm += x * x
        norm = sqrt(norm)
        if (norm > 1e-6f) {
            for (i in v.indices) v[i] /= norm
        }
    }
}
''')

# ==============================================================================
# 3. HistoryStore.kt
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/HistoryStore.kt", r'''
package com.example.myanmarasr

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

data class HistoryItem(
    val id: Long,
    val title: String,
    val date: String,
    val rawText: String,
    val aiText: String,
    val audioUri: String
)

object HistoryStore {
    private const val FILE_NAME = "history.json"

    fun loadAll(context: Context): MutableList<HistoryItem> {
        val file = File(context.filesDir, FILE_NAME)
        if (!file.exists()) return mutableListOf()
        return try {
            val arr = JSONArray(file.readText(Charsets.UTF_8))
            val list = mutableListOf<HistoryItem>()
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                list.add(
                    HistoryItem(
                        id = o.optLong("id", System.currentTimeMillis()),
                        title = o.optString("title", "Recording"),
                        date = o.optString("date", ""),
                        rawText = o.optString("rawText", ""),
                        aiText = o.optString("aiText", ""),
                        audioUri = o.optString("audioUri", "")
                    )
                )
            }
            list
        } catch (_: Throwable) {
            mutableListOf()
        }
    }

    fun saveOrUpdate(context: Context, item: HistoryItem) {
        val list = loadAll(context)
        val idx = list.indexOfFirst { it.id == item.id }
        if (idx >= 0) {
            list[idx] = item
        } else {
            list.add(0, item)
        }
        writeAll(context, list)
    }

    fun delete(context: Context, id: Long) {
        val list = loadAll(context)
        list.removeAll { it.id == id }
        writeAll(context, list)
    }

    fun nowFormatted(): String {
        return SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault()).format(Date())
    }

    private fun writeAll(context: Context, list: List<HistoryItem>) {
        val arr = JSONArray()
        for (it in list) {
            arr.put(
                JSONObject().apply {
                    put("id", it.id)
                    put("title", it.title)
                    put("date", it.date)
                    put("rawText", it.rawText)
                    put("aiText", it.aiText)
                    put("audioUri", it.audioUri)
                }
            )
        }
        File(context.filesDir, FILE_NAME).writeText(arr.toString(), Charsets.UTF_8)
    }
}
''')

# ==============================================================================
# 4. TranscriptionService.kt (Supports Audio & Video .mp4 via MediaExtractor)
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/TranscriptionService.kt", r'''
package com.example.myanmarasr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.sqrt

object TranscriptionState {
    @Volatile var modelReady: Boolean = false
    @Volatile var isRunning: Boolean = false
    @Volatile var progress: Int = 0
    @Volatile var status: String = "Model ကို ပြင်ဆင်နေပါသည်..."
    @Volatile var rawTranscript: String = ""
    @Volatile var aiResultText: String = ""
    @Volatile var currentTitle: String = "Recording"
    @Volatile var currentAudioUri: String = ""
    @Volatile var currentRecordId: Long = 0L

    var ortEnv: OrtEnvironment? = null
    var ortSession: OrtSession? = null
    var idToToken: Map<Int, String> = emptyMap()

    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile var onUpdate: ((finished: Boolean) -> Unit)? = null

    fun notifyUI(finished: Boolean = false) {
        mainHandler.post { onUpdate?.invoke(finished) }
    }

    @Synchronized
    fun ensureModelLoaded(context: Context) {
        if (modelReady && ortSession != null) return
        val modelPath = assetFilePath(context, "model.onnx")
        ortEnv = OrtEnvironment.getEnvironment()
        val opts = OrtSession.SessionOptions()
        opts.setIntraOpNumThreads(4)
        ortSession = ortEnv!!.createSession(modelPath, opts)

        val jsonStr = context.assets.open("vocab.json").bufferedReader().use { it.readText() }
        val json = JSONObject(jsonStr)
        val map = mutableMapOf<Int, String>()
        val keys = json.keys()
        while (keys.hasNext()) {
            val tok = keys.next()
            map[json.getInt(tok)] = tok
        }
        idToToken = map
        modelReady = true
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
}

class TranscriptionService : Service() {

    companion object {
        const val ACTION_START = "com.example.myanmarasr.ACTION_START"
        const val ACTION_CANCEL = "com.example.myanmarasr.ACTION_CANCEL"
        const val EXTRA_URI = "extra_uri"
        const val EXTRA_TITLE = "extra_title"
        const val EXTRA_VAD = "extra_vad"
        const val EXTRA_SPEAKER = "extra_speaker"
        const val EXTRA_SPACE = "extra_space"
        private const val CHANNEL_ID = "myanmar_asr_bg"
        private const val NOTIF_ID = 1001
    }

    private val serviceScope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var currentJob: Job? = null
    @Volatile private var cancelled = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_CANCEL) {
            cancelled = true
            currentJob?.cancel()
            TranscriptionState.isRunning = false
            TranscriptionState.status = "ပယ်ဖျက်လိုက်ပါပြီ"
            TranscriptionState.notifyUI(true)
            stopForegroundCompat()
            stopSelf()
            return START_NOT_STICKY
        }

        val uriStr = intent?.getStringExtra(EXTRA_URI) ?: return START_NOT_STICKY
        val title = intent.getStringExtra(EXTRA_TITLE) ?: "Recording"
        val useVad = intent.getBooleanExtra(EXTRA_VAD, true)
        val useSpeaker = intent.getBooleanExtra(EXTRA_SPEAKER, true)
        val useSpace = intent.getBooleanExtra(EXTRA_SPACE, false)

        createNotificationChannel()
        startForegroundCompat(buildNotification("မြန်မာစာ ပြောင်းနေပါသည်...", 0))

        cancelled = false
        currentJob?.cancel()
        TranscriptionState.isRunning = true
        TranscriptionState.progress = 0
        TranscriptionState.rawTranscript = ""
        TranscriptionState.aiResultText = ""
        TranscriptionState.currentTitle = title
        TranscriptionState.currentAudioUri = uriStr
        TranscriptionState.currentRecordId = System.currentTimeMillis()
        TranscriptionState.status = "အသံ/ဗီဒီယိုဖိုင်ကို စတင်ဖတ်နေပါသည်..."
        TranscriptionState.notifyUI(false)

        currentJob = serviceScope.launch {
            try {
                TranscriptionState.ensureModelLoaded(applicationContext)
                val joinSep = if (useSpace) " " else ""
                val fullText = StringBuilder()
                val segs = streamDecodeAndTranscribe(
                    Uri.parse(uriStr), useVad, useSpeaker, joinSep
                ) { pct, segIdx, lineText ->
                    if (lineText.isNotEmpty()) {
                        if (fullText.isNotEmpty()) fullText.append("\n\n")
                        fullText.append(lineText)
                        TranscriptionState.rawTranscript = fullText.toString()
                    }
                    TranscriptionState.progress = pct
                    TranscriptionState.status = "မြန်မာစာ ပြောင်းနေပါသည်... $pct% (အပိုင်း $segIdx)"
                    updateNotification("မြန်မာစာ ပြောင်းနေပါသည်... $pct%", pct)
                    TranscriptionState.notifyUI(false)
                }

                if (cancelled) {
                    TranscriptionState.status = "ပယ်ဖျက်လိုက်ပါပြီ"
                } else if (segs == 0) {
                    TranscriptionState.progress = 100
                    TranscriptionState.status = "အသံမတွေ့ပါ (VAD ကို ဖြုတ်ပြီး ထပ်စမ်းကြည့်ပါ)"
                } else {
                    TranscriptionState.progress = 100
                    TranscriptionState.status = "ပြောင်းလဲပြီးပါပြီ (100% - အပိုင်း $segs ခု)"
                    HistoryStore.saveOrUpdate(
                        applicationContext,
                        HistoryItem(
                            id = TranscriptionState.currentRecordId,
                            title = title,
                            date = HistoryStore.nowFormatted(),
                            rawText = TranscriptionState.rawTranscript,
                            aiText = "",
                            audioUri = uriStr
                        )
                    )
                }
            } catch (_: CancellationException) {
                TranscriptionState.status = "ပယ်ဖျက်လိုက်ပါပြီ"
            } catch (t: Throwable) {
                TranscriptionState.status = "အမှားဖြစ်ပေါ်ပါသည်: ${t.javaClass.simpleName}: ${t.message}"
            } finally {
                TranscriptionState.isRunning = false
                TranscriptionState.notifyUI(true)
                stopForegroundCompat()
                stopSelf()
            }
        }

        return START_NOT_STICKY
    }

    private fun formatTime(sec: Double): String {
        val total = maxOf(0, sec.toInt())
        return String.format("%02d:%02d", total / 60, total % 60)
    }

    private fun streamDecodeAndTranscribe(
        uri: Uri,
        useVad: Boolean,
        useSpeaker: Boolean,
        joinSep: String,
        onSegmentDone: (Int, Int, String) -> Unit
    ): Int {
        val extractor = MediaExtractor()
        extractor.setDataSource(applicationContext, uri, null)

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
            throw IllegalArgumentException("ဤဖိုင်တွင် Audio track မတွေ့ပါ")
        }

        val totalDurationSec = if (format.containsKey(MediaFormat.KEY_DURATION)) {
            format.getLong(MediaFormat.KEY_DURATION) / 1_000_000.0
        } else {
            0.0
        }

        extractor.selectTrack(audioTrackIndex)
        val mime = format.getString(MediaFormat.KEY_MIME)!!
        var srcSampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
        var channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)

        val codec = MediaCodec.createDecoderByType(mime)
        codec.configure(format, null, null, 0)
        codec.start()

        val speakerTracker = SpeakerTracker()
        val maxSegSamples = 15 * 16000
        val segBuf = FloatArray(maxSegSamples)
        var segPos = 0
        var segStartSec = 0.0
        var segCount = 0

        val frameSize = 800
        val frameBuf = FloatArray(frameSize)
        var framePos = 0
        val preRollSize = 3200
        val preRoll = FloatArray(preRollSize)
        var preRollPos = 0
        var preRollFilled = false

        var inSpeech = !useVad
        var silenceFrames = 0
        var currentTimeSec = 0.0
        var phase = 0.0
        var noiseFloor = 0.004f
        var lastPctUpdate = -1

        fun calcPct(): Int {
            return if (totalDurationSec > 0.5) {
                ((currentTimeSec / totalDurationSec) * 100.0).toInt().coerceIn(0, 99)
            } else {
                0
            }
        }

        fun flushSegment() {
            if (cancelled) return
            if (segPos >= 6400) {
                segCount++
                val text = runInference(segBuf, segPos, joinSep)
                val pct = calcPct()
                if (text.isNotEmpty()) {
                    val ts = formatTime(segStartSec)
                    val line = if (useSpeaker) {
                        val spk = speakerTracker.assignSpeaker(segBuf, segPos)
                        "[$ts] Speaker $spk: $text"
                    } else {
                        "[$ts] $text"
                    }
                    onSegmentDone(pct, segCount, line)
                } else {
                    onSegmentDone(pct, segCount, "")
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
            if (cancelled) return
            var sumSq = 0f
            for (v in f) sumSq += v * v
            val rms = sqrt(sumSq / f.size)

            noiseFloor = if (rms < noiseFloor) {
                0.90f * noiseFloor + 0.10f * rms
            } else {
                0.994f * noiseFloor + 0.006f * rms
            }
            val dynThreshold = maxOf(0.008f, noiseFloor * 2.2f)

            if (!useVad) {
                if (segPos == 0) segStartSec = currentTimeSec
                val copyLen = minOf(f.size, maxSegSamples - segPos)
                System.arraycopy(f, 0, segBuf, segPos, copyLen)
                segPos += copyLen
                if (segPos >= maxSegSamples) flushSegment()
            } else {
                if (!inSpeech) {
                    if (rms > dynThreshold) {
                        inSpeech = true
                        silenceFrames = 0
                        segStartSec = maxOf(0.0, currentTimeSec - 0.2)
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
                    if (rms > dynThreshold) {
                        silenceFrames = 0
                    } else {
                        silenceFrames++
                    }
                    if (silenceFrames >= 12 || segPos >= maxSegSamples) {
                        flushSegment()
                    }
                }
            }
            currentTimeSec += 0.05
            val pct = calcPct()
            if (pct > lastPctUpdate && pct % 2 == 0) {
                lastPctUpdate = pct
                TranscriptionState.progress = pct
                TranscriptionState.status = "မြန်မာစာ ပြောင်းနေပါသည်... $pct%"
                updateNotification("မြန်မာစာ ပြောင်းနေပါသည်... $pct%", pct)
                TranscriptionState.notifyUI(false)
            }
        }

        val info = MediaCodec.BufferInfo()
        var isEOS = false
        var emptyEosLoops = 0

        try {
            while (!cancelled) {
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
                            while (pos < frameCount && !cancelled) {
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

            if (!cancelled && segPos >= 6400) {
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
        val env = TranscriptionState.ortEnv ?: throw IllegalStateException("ORT Env not ready")
        val session = TranscriptionState.ortSession ?: throw IllegalStateException("Model not loaded")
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
                    val tok = TranscriptionState.idToToken[id.toInt()]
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

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                CHANNEL_ID,
                "Myanmar ASR Background",
                NotificationManager.IMPORTANCE_LOW
            )
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(ch)
        }
    }

    private fun buildNotification(text: String, progress: Int): Notification {
        val openIntent = Intent(this, MainActivity::class.java)
        val piFlags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        } else {
            PendingIntent.FLAG_UPDATE_CURRENT
        }
        val pi = PendingIntent.getActivity(this, 0, openIntent, piFlags)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("Myanmar ASR")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setProgress(100, progress, progress == 0)
            .build()
    }

    private fun updateNotification(text: String, progress: Int) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.notify(NOTIF_ID, buildNotification(text, progress))
    }

    private fun startForegroundCompat(notif: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(NOTIF_ID, notif)
        }
    }

    private fun stopForegroundCompat() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } else {
            @Suppress("DEPRECATION")
            stopForeground(true)
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        cancelled = true
        serviceScope.cancel()
    }
}
''')

# ==============================================================================
# 5. MainActivity.kt (v4.0: Modern UI + Dark Mode + Video .mp4 + Ask AI)
# ==============================================================================
write_file("app/src/main/java/com/example/myanmarasr/MainActivity.kt", r'''
package com.example.myanmarasr

import android.Manifest
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

class MainActivity : AppCompatActivity() {

    private lateinit var statusText: TextView
    private lateinit var progressBar: ProgressBar
    private lateinit var cancelBtn: TextView
    private lateinit var pickBtn: TextView
    private lateinit var askAiBtn: TextView
    private lateinit var aiBtn: TextView
    private lateinit var historyBtn: TextView
    private lateinit var moreBtn: TextView
    private lateinit var themeBtn: TextView
    private lateinit var rawTabBtn: TextView
    private lateinit var aiTabBtn: TextView
    private lateinit var playerCard: LinearLayout
    private lateinit var playPauseBtn: TextView
    private lateinit var jumpBtn: TextView
    private lateinit var playerTimeText: TextView
    private lateinit var resultEdit: EditText
    private lateinit var copyBtn: TextView
    private lateinit var exportBtn: TextView
    private lateinit var vadCheck: CheckBox
    private lateinit var speakerCheck: CheckBox
    private lateinit var spaceCheck: CheckBox

    private var rawTranscript: String = ""
    private var aiResultText: String = ""
    private var showingAiTab: Boolean = false
    private var currentRecordId: Long = 0L
    private var currentTitle: String = "Recording"
    private var currentAudioUri: Uri? = null

    private var mediaPlayer: MediaPlayer? = null
    private var playerTimerJob: Job? = null

    private var pendingExportContent: String = ""
    private val scope = CoroutineScope(Dispatchers.Main + SupervisorJob())
    private val prefsName = "myanmar_asr_prefs"

    // Palette colors (updated per Light/Dark mode)
    private var colBg = 0
    private var colCard = 0
    private var colBorder = 0
    private var colPrimary = 0
    private var colSecondary = 0
    private var colAccent = 0
    private var colText = 0
    private var colSubText = 0
    private var colDanger = 0

    // Supports both Audio & Video (.mp4, .mkv, .mov, etc.)
    private val pickMediaLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) {
            try {
                contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            } catch (_: Throwable) {}
            startBackgroundTranscription(uri)
        }
    }

    private val createTxtLauncher = registerForActivityResult(ActivityResultContracts.CreateDocument("text/plain")) { uri: Uri? ->
        if (uri != null) writeTextToUri(uri, pendingExportContent)
    }

    private val createSrtLauncher = registerForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri: Uri? ->
        if (uri != null) writeTextToUri(uri, pendingExportContent)
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun isDarkMode(): Boolean =
        (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES

    private fun applySavedTheme() {
        val mode = getSharedPreferences(prefsName, Context.MODE_PRIVATE).getInt("theme_mode", 0)
        val desired = when (mode) {
            1 -> AppCompatDelegate.MODE_NIGHT_NO
            2 -> AppCompatDelegate.MODE_NIGHT_YES
            else -> AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
        }
        if (AppCompatDelegate.getDefaultNightMode() != desired) {
            AppCompatDelegate.setDefaultNightMode(desired)
        }
    }

    private fun initPalette() {
        if (isDarkMode()) {
            colBg = Color.parseColor("#0F172A")
            colCard = Color.parseColor("#1E293B")
            colBorder = Color.parseColor("#334155")
            colPrimary = Color.parseColor("#3B82F6")
            colSecondary = Color.parseColor("#283548")
            colAccent = Color.parseColor("#6366F1")
            colText = Color.parseColor("#F1F5F9")
            colSubText = Color.parseColor("#94A3B8")
            colDanger = Color.parseColor("#EF4444")
        } else {
            colBg = Color.parseColor("#F1F5F9")
            colCard = Color.parseColor("#FFFFFF")
            colBorder = Color.parseColor("#CBD5E1")
            colPrimary = Color.parseColor("#2563EB")
            colSecondary = Color.parseColor("#E2E8F0")
            colAccent = Color.parseColor("#4F46E5")
            colText = Color.parseColor("#0F172A")
            colSubText = Color.parseColor("#475569")
            colDanger = Color.parseColor("#DC2626")
        }
    }

    private fun roundedBg(fill: Int, radiusDp: Int = 12, stroke: Int? = null): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(fill)
            if (stroke != null) setStroke(dp(1), stroke)
        }
    }

    private fun makePillBtn(
        label: String,
        bgColor: Int,
        textColor: Int,
        textSizeSp: Float = 12f,
        onClick: () -> Unit
    ): TextView {
        return TextView(this).apply {
            text = label
            textSize = textSizeSp
            setTextColor(textColor)
            setTypeface(null, Typeface.BOLD)
            gravity = Gravity.CENTER
            background = roundedBg(bgColor, 10)
            setPadding(dp(10), dp(10), dp(10), dp(10))
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        applySavedTheme()
        super.onCreate(savedInstanceState)
        initPalette()

        window.statusBarColor = colBg
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = if (isDarkMode()) 0 else View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
            }
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(colBg)
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }

        // Header Row: App Title + Dark/Light Toggle
        val headerRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(8))
        }

        val titleCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        val title = TextView(this).apply {
            text = "Myanmar ASR v4.0"
            textSize = 19f
            setTextColor(colText)
            setTypeface(null, Typeface.BOLD)
        }

        val subtitle = TextView(this).apply {
            text = "Offline Audio / Video (.mp4) + Ask AI"
            textSize = 11f
            setTextColor(colSubText)
        }

        titleCol.addView(title)
        titleCol.addView(subtitle)

        themeBtn = makePillBtn(
            if (isDarkMode()) "Light" else "Dark",
            colSecondary,
            colText,
            11f
        ) { toggleDarkMode() }

        headerRow.addView(titleCol)
        headerRow.addView(themeBtn)

        // Status Card (Status + Progress + Cancel)
        val statusCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(colCard, 12, colBorder)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }

        statusText = TextView(this).apply {
            text = TranscriptionState.status
            textSize = 12.5f
            setTextColor(colSubText)
        }

        val progRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(4), 0, 0)
        }

        progressBar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            progress = 0
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(8)
            }
        }

        cancelBtn = makePillBtn("Cancel", colDanger, Color.WHITE, 11f) {
            val i = Intent(this@MainActivity, TranscriptionService::class.java).apply {
                action = TranscriptionService.ACTION_CANCEL
            }
            startService(i)
        }.apply { visibility = View.GONE }

        progRow.addView(progressBar)
        progRow.addView(cancelBtn)
        statusCard.addView(statusText)
        statusCard.addView(progRow)

        // Action Row 1: Pick Audio/Video + Ask AI + AI Minutes
        val btnRow1 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(6) }
        }

        pickBtn = makePillBtn("Audio / Video", colPrimary, Color.WHITE, 12f) {
            pickMediaLauncher.launch(arrayOf("audio/*", "video/*"))
        }.apply {
            isEnabled = false
            alpha = 0.5f
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.3f).apply {
                marginEnd = dp(6)
            }
        }

        askAiBtn = makePillBtn("Ask AI", colAccent, Color.WHITE, 12f) {
            showAskAiDialog()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.9f).apply {
                marginEnd = dp(6)
            }
        }

        aiBtn = makePillBtn("AI Minutes", colAccent, Color.WHITE, 12f) {
            showAiMenu()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.1f)
        }

        btnRow1.addView(pickBtn)
        btnRow1.addView(askAiBtn)
        btnRow1.addView(aiBtn)

        // Action Row 2: History + Tools + Options
        val btnRow2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(6) }
        }

        historyBtn = makePillBtn("History", colSecondary, colText, 11.5f) {
            showHistoryDialog()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        }

        moreBtn = makePillBtn("Tools", colSecondary, colText, 11.5f) {
            showToolsMenu()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        btnRow2.addView(historyBtn)
        btnRow2.addView(moreBtn)

        // Options Row (VAD, Speaker, Space)
        val optRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(4), 0, dp(4), dp(4))
        }

        vadCheck = CheckBox(this).apply {
            text = "VAD"
            textSize = 12f
            setTextColor(colText)
            isChecked = true
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        speakerCheck = CheckBox(this).apply {
            text = "Speaker ခွဲ"
            textSize = 12f
            setTextColor(colText)
            isChecked = true
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.3f)
        }

        spaceCheck = CheckBox(this).apply {
            text = "Space"
            textSize = 12f
            setTextColor(colText)
            isChecked = false
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        optRow.addView(vadCheck)
        optRow.addView(speakerCheck)
        optRow.addView(spaceCheck)

        // Mini Audio Player Card
        playerCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(colCard, 10, colBorder)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(6) }
        }

        playPauseBtn = makePillBtn("Play", colPrimary, Color.WHITE, 11f) {
            togglePlayPause()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(6) }
        }

        jumpBtn = makePillBtn("Jump [00:00]", colSecondary, colText, 11f) {
            showTimestampJumpDialog()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(8) }
        }

        playerTimeText = TextView(this).apply {
            text = "00:00 / 00:00"
            textSize = 12f
            setTextColor(colSubText)
        }

        playerCard.addView(playPauseBtn)
        playerCard.addView(jumpBtn)
        playerCard.addView(playerTimeText)

        // Tab Row (Raw vs AI)
        val tabRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(6) }
        }

        rawTabBtn = makePillBtn("မူရင်းစာသား (Offline)", colPrimary, Color.WHITE, 11.5f) {
            switchTab(false)
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        }

        aiTabBtn = makePillBtn("AI ရလဒ်", colSecondary, colText, 11.5f) {
            switchTab(true)
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        tabRow.addView(rawTabBtn)
        tabRow.addView(aiTabBtn)

        // Main Transcript Editor Card
        val savedFont = getSavedFontSize()
        resultEdit = EditText(this).apply {
            hint = "Audio သို့မဟုတ် Video (.mp4) ဖိုင်ရွေးလိုက်ပါက ပြောင်းလဲပြီးသား မြန်မာစာ ဤနေရာတွင် ပေါ်လာပါမည်..."
            setHintTextColor(colSubText)
            setTextColor(colText)
            background = roundedBg(colCard, 12, colBorder)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            gravity = Gravity.TOP or Gravity.START
            minLines = 8
            textSize = savedFont
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply { bottomMargin = dp(8) }
        }

        // Bottom Row: Copy + Export/Share
        val bottomRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

        copyBtn = makePillBtn("Copy ကူးမည်", colSecondary, colText, 12f) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("Myanmar Text", resultEdit.text.toString()))
            Toast.makeText(this@MainActivity, "Copy ကူးပြီးပါပြီ", Toast.LENGTH_SHORT).show()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        }

        exportBtn = makePillBtn("Export / Share", colPrimary, Color.WHITE, 12f) {
            showExportMenu()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }

        bottomRow.addView(copyBtn)
        bottomRow.addView(exportBtn)

        root.addView(headerRow)
        root.addView(statusCard)
        root.addView(btnRow1)
        root.addView(btnRow2)
        root.addView(optRow)
        root.addView(playerCard)
        root.addView(tabRow)
        root.addView(resultEdit)
        root.addView(bottomRow)
        setContentView(root)

        // Restore in-memory state (e.g., after Dark Mode switch)
        rawTranscript = TranscriptionState.rawTranscript
        aiResultText = TranscriptionState.aiResultText
        currentRecordId = TranscriptionState.currentRecordId
        currentTitle = TranscriptionState.currentTitle
        if (TranscriptionState.currentAudioUri.isNotEmpty()) {
            setupAudioPlayer(Uri.parse(TranscriptionState.currentAudioUri))
        }
        resultEdit.setText(if (showingAiTab) aiResultText else rawTranscript)

        updateTabStyles()
        bindTranscriptionState()
        loadModelIfNeeded()
    }

    private fun toggleDarkMode() {
        // Save unsaved text to state before Activity recreates
        if (showingAiTab) {
            aiResultText = resultEdit.text.toString()
            TranscriptionState.aiResultText = aiResultText
        } else {
            rawTranscript = resultEdit.text.toString()
            TranscriptionState.rawTranscript = rawTranscript
        }
        val nextMode = if (isDarkMode()) 1 else 2
        getSharedPreferences(prefsName, Context.MODE_PRIVATE).edit().putInt("theme_mode", nextMode).apply()
        AppCompatDelegate.setDefaultNightMode(
            if (nextMode == 1) AppCompatDelegate.MODE_NIGHT_NO else AppCompatDelegate.MODE_NIGHT_YES
        )
    }

    private fun getSavedFontSize(): Float =
        getSharedPreferences(prefsName, Context.MODE_PRIVATE).getFloat("font_size", 15f)

    private fun showFontSizeDialog() {
        val sizes = arrayOf("သေး (13sp)", "ပုံမှန် (15sp)", "ကြီး (18sp)", "အကြီးဆုံး (21sp)")
        val vals = floatArrayOf(13f, 15f, 18f, 21f)
        AlertDialog.Builder(this)
            .setTitle("စာလုံးအရွယ်အစား ရွေးပါ")
            .setItems(sizes) { _, which ->
                val sz = vals[which]
                getSharedPreferences(prefsName, Context.MODE_PRIVATE).edit().putFloat("font_size", sz).apply()
                resultEdit.textSize = sz
            }
            .show()
    }

    private fun setPickEnabled(enabled: Boolean) {
        pickBtn.isEnabled = enabled
        pickBtn.alpha = if (enabled) 1.0f else 0.45f
    }

    private fun loadModelIfNeeded() {
        if (TranscriptionState.modelReady) {
            setPickEnabled(!TranscriptionState.isRunning)
            if (!TranscriptionState.isRunning && TranscriptionState.rawTranscript.isEmpty()) {
                statusText.text = "အသင့်ဖြစ်ပါပြီ (Audio / Video ဖိုင် ရွေးနိုင်ပါသည်)"
            }
            return
        }
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    TranscriptionState.ensureModelLoaded(applicationContext)
                }
                statusText.text = "အသင့်ဖြစ်ပါပြီ (Audio / Video ဖိုင် ရွေးနိုင်ပါသည်)"
                setPickEnabled(true)
            } catch (t: Throwable) {
                statusText.text = "Model ဖွင့်မရပါ: ${t.message}"
            }
        }
    }

    private fun bindTranscriptionState() {
        TranscriptionState.onUpdate = { finished ->
            statusText.text = TranscriptionState.status
            progressBar.progress = TranscriptionState.progress
            val running = TranscriptionState.isRunning
            progressBar.visibility = if (running) View.VISIBLE else View.GONE
            cancelBtn.visibility = if (running) View.VISIBLE else View.GONE
            setPickEnabled(!running && TranscriptionState.modelReady)
            aiBtn.isEnabled = !running
            askAiBtn.isEnabled = !running

            if (TranscriptionState.rawTranscript.isNotEmpty()) {
                rawTranscript = TranscriptionState.rawTranscript
                currentRecordId = TranscriptionState.currentRecordId
                currentTitle = TranscriptionState.currentTitle
                if (!showingAiTab) {
                    resultEdit.setText(rawTranscript)
                }
            }
            if (finished && TranscriptionState.currentAudioUri.isNotEmpty()) {
                setupAudioPlayer(Uri.parse(TranscriptionState.currentAudioUri))
            }
        }
        if (TranscriptionState.isRunning || TranscriptionState.rawTranscript.isNotEmpty()) {
            TranscriptionState.onUpdate?.invoke(!TranscriptionState.isRunning)
        }
    }

    private fun startBackgroundTranscription(uri: Uri) {
        releasePlayer()
        val displayName = getFileName(uri)
        currentTitle = displayName
        currentAudioUri = uri
        rawTranscript = ""
        aiResultText = ""
        TranscriptionState.rawTranscript = ""
        TranscriptionState.aiResultText = ""
        showingAiTab = false
        updateTabStyles()
        resultEdit.setText("")
        setupAudioPlayer(uri)

        val intent = Intent(this, TranscriptionService::class.java).apply {
            action = TranscriptionService.ACTION_START
            putExtra(TranscriptionService.EXTRA_URI, uri.toString())
            putExtra(TranscriptionService.EXTRA_TITLE, displayName)
            putExtra(TranscriptionService.EXTRA_VAD, vadCheck.isChecked)
            putExtra(TranscriptionService.EXTRA_SPEAKER, speakerCheck.isChecked)
            putExtra(TranscriptionService.EXTRA_SPACE, spaceCheck.isChecked)
        }
        ContextCompat.startForegroundService(this, intent)
    }

    private fun getFileName(uri: Uri): String {
        try {
            contentResolver.query(uri, null, null, null, null)?.use { c ->
                val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (idx >= 0 && c.moveToFirst()) {
                    return c.getString(idx)
                }
            }
        } catch (_: Throwable) {}
        return "Media_${HistoryStore.nowFormatted()}"
    }

    private fun switchTab(showAi: Boolean) {
        if (showingAiTab) {
            aiResultText = resultEdit.text.toString()
            TranscriptionState.aiResultText = aiResultText
        } else {
            rawTranscript = resultEdit.text.toString()
            TranscriptionState.rawTranscript = rawTranscript
        }
        showingAiTab = showAi
        resultEdit.setText(if (showingAiTab) aiResultText else rawTranscript)
        updateTabStyles()
    }

    private fun updateTabStyles() {
        rawTabBtn.background = roundedBg(if (!showingAiTab) colPrimary else colSecondary, 10)
        rawTabBtn.setTextColor(if (!showingAiTab) Color.WHITE else colText)
        aiTabBtn.background = roundedBg(if (showingAiTab) colPrimary else colSecondary, 10)
        aiTabBtn.setTextColor(if (showingAiTab) Color.WHITE else colText)
    }

    // =========================================================================
    // Mini Audio/Video Player + Timestamp Jump
    // =========================================================================
    private fun setupAudioPlayer(uri: Uri) {
        releasePlayer()
        currentAudioUri = uri
        try {
            val mp = MediaPlayer()
            mp.setDataSource(this, uri)
            mp.prepare()
            mp.setOnCompletionListener {
                playPauseBtn.text = "Play"
            }
            mediaPlayer = mp
            playerCard.visibility = View.VISIBLE
            playPauseBtn.text = "Play"
            updatePlayerTime()
        } catch (_: Throwable) {
            playerCard.visibility = View.GONE
        }
    }

    private fun togglePlayPause() {
        val mp = mediaPlayer ?: return
        if (mp.isPlaying) {
            mp.pause()
            playPauseBtn.text = "Play"
            playerTimerJob?.cancel()
        } else {
            mp.start()
            playPauseBtn.text = "Pause"
            startPlayerTimer()
        }
    }

    private fun startPlayerTimer() {
        playerTimerJob?.cancel()
        playerTimerJob = scope.launch {
            while (isActive && mediaPlayer?.isPlaying == true) {
                updatePlayerTime()
                delay(500)
            }
        }
    }

    private fun updatePlayerTime() {
        val mp = mediaPlayer ?: return
        val cur = mp.currentPosition / 1000
        val dur = mp.duration / 1000
        playerTimeText.text = String.format("%02d:%02d / %02d:%02d", cur / 60, cur % 60, dur / 60, dur % 60)
    }

    private fun showTimestampJumpDialog() {
        val text = if (!showingAiTab) resultEdit.text.toString() else rawTranscript
        val regex = Regex("\\[(\\d{2}):(\\d{2})\\]\\s*(.*)")
        val matches = regex.findAll(text).toList()
        if (matches.isEmpty()) {
            Toast.makeText(this, "Timestamp မတွေ့ပါ", Toast.LENGTH_SHORT).show()
            return
        }
        val labels = matches.map { m ->
            val preview = m.groupValues[3].take(35)
            "[${m.groupValues[1]}:${m.groupValues[2]}] $preview"
        }.toTypedArray()

        AlertDialog.Builder(this)
            .setTitle("နားထောင်လိုသော အချိန် ရွေးပါ")
            .setItems(labels) { _, which ->
                val m = matches[which]
                val sec = m.groupValues[1].toInt() * 60 + m.groupValues[2].toInt()
                val mp = mediaPlayer ?: return@setItems
                mp.seekTo(sec * 1000)
                mp.start()
                playPauseBtn.text = "Pause"
                updatePlayerTime()
                startPlayerTimer()
            }
            .show()
    }

    private fun releasePlayer() {
        playerTimerJob?.cancel()
        try { mediaPlayer?.stop() } catch (_: Throwable) {}
        try { mediaPlayer?.release() } catch (_: Throwable) {}
        mediaPlayer = null
    }

    // =========================================================================
    // Ask AI (Interactive Q&A on Current Transcript)
    // =========================================================================
    private fun showAskAiDialog() {
        val currentRaw = if (!showingAiTab) resultEdit.text.toString().trim() else rawTranscript.trim()
        if (currentRaw.isEmpty()) {
            Toast.makeText(this, "အရင်ဆုံး Audio/Video ကို စာပြောင်းပေးပါ", Toast.LENGTH_SHORT).show()
            return
        }
        rawTranscript = currentRaw
        TranscriptionState.rawTranscript = currentRaw

        val apiKey = getSavedApiKey()
        if (apiKey.isEmpty()) {
            Toast.makeText(this, "Gemini API Key အရင်ထည့်ပေးပါ", Toast.LENGTH_SHORT).show()
            showApiKeyDialog()
            return
        }

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(8))
        }

        val qaScroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(240)
            ).apply { bottomMargin = dp(10) }
        }

        val qaOutput = TextView(this).apply {
            text = "စာသားထဲမှ သိချင်သည်များကို အောက်တွင် ရိုက်မေးနိုင်ပါသည် (ဥပမာ - Deadline ဘယ်နေ့လဲ?၊ အဓိကအချက် ၃ ချက်ပြောပါ)။"
            textSize = 14f
            setTextColor(colText)
            setTextIsSelectable(true)
            setPadding(dp(8), dp(8), dp(8), dp(8))
        }
        qaScroll.addView(qaOutput)

        val qInput = EditText(this).apply {
            hint = "မေးခွန်း ရိုက်ထည့်ပါ..."
            minLines = 2
            maxLines = 4
        }

        val askRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, dp(8), 0, 0)
        }

        val sendBtn = makePillBtn("မေးမည်", colPrimary, Color.WHITE, 12f) {}.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        }

        val copyAnsBtn = makePillBtn("Copy", colSecondary, colText, 12f) {
            val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("Ask AI Answer", qaOutput.text.toString()))
            Toast.makeText(this, "Copy ကူးပြီးပါပြီ", Toast.LENGTH_SHORT).show()
        }.apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.6f)
        }

        val chatLog = StringBuilder()

        sendBtn.setOnClickListener {
            val q = qInput.text.toString().trim()
            if (q.isEmpty()) return@setOnClickListener
            sendBtn.isEnabled = false
            sendBtn.alpha = 0.5f
            qInput.setText("")

            if (chatLog.isNotEmpty()) chatLog.append("\n\n")
            chatLog.append("Q: $q\nA: ရှာဖွေဖြေဆိုနေပါသည်...")
            qaOutput.text = chatLog.toString()
            qaScroll.post { qaScroll.fullScroll(View.FOCUS_DOWN) }

            val prompt = "အောက်ပါ Recording စာသား (Transcript) ကို အခြေခံပြီး အသုံးပြုသူ၏ မေးခွန်းကို မြန်မာဘာသာဖြင့် တိကျရှင်းလင်းစွာ ဖြေဆိုပေးပါ။ စာသားထဲတွင် မပါဝင်ပါက မပါဝင်ကြောင်း ရိုးသားစွာ ပြောပြပါ။\n\n[Transcript]\n$rawTranscript\n\n[Question]\n$q"

            scope.launch {
                try {
                    val ans = withContext(Dispatchers.IO) {
                        callGeminiApi(apiKey, getSavedModel(), prompt)
                    }
                    val idx = chatLog.lastIndexOf("A: ရှာဖွေဖြေဆိုနေပါသည်...")
                    if (idx >= 0) chatLog.replace(idx, chatLog.length, "A: $ans")
                    qaOutput.text = chatLog.toString()
                } catch (t: Throwable) {
                    val idx = chatLog.lastIndexOf("A: ရှာဖွေဖြေဆိုနေပါသည်...")
                    if (idx >= 0) chatLog.replace(idx, chatLog.length, "A: Error — ${t.message}")
                    qaOutput.text = chatLog.toString()
                } finally {
                    sendBtn.isEnabled = true
                    sendBtn.alpha = 1.0f
                    qaScroll.post { qaScroll.fullScroll(View.FOCUS_DOWN) }
                }
            }
        }

        askRow.addView(sendBtn)
        askRow.addView(copyAnsBtn)

        container.addView(qaScroll)
        container.addView(qInput)
        container.addView(askRow)

        AlertDialog.Builder(this)
            .setTitle("Ask AI (${getSavedModel()})")
            .setView(container)
            .setNegativeButton("ပိတ်မည်", null)
            .show()
    }

    // =========================================================================
    // Tools Menu: Speaker Rename, Font Size, API Key & Model, Save History
    // =========================================================================
    private fun showToolsMenu() {
        val opts = arrayOf(
            "၁။ Speaker နာမည် ပြောင်းမည် (Rename)",
            "၂။ စာလုံးအရွယ်အစား ပြောင်းမည် (Font Size)",
            "၃။ Gemini API Key နှင့် Model ပြင်မည်",
            "၄။ လက်ရှိစာသား History ထဲ သိမ်းမည်"
        )
        AlertDialog.Builder(this)
            .setTitle("Tools")
            .setItems(opts) { _, which ->
                when (which) {
                    0 -> showSpeakerRenameDialog()
                    1 -> showFontSizeDialog()
                    2 -> showApiKeyDialog()
                    3 -> saveCurrentToHistory()
                }
            }
            .show()
    }

    private fun showSpeakerRenameDialog() {
        if (!showingAiTab) rawTranscript = resultEdit.text.toString()
        val found = Regex("Speaker \\d+").findAll(rawTranscript).map { it.value }.distinct().toList()
        if (found.isEmpty()) {
            Toast.makeText(this, "Speaker 1, 2 စာသား မတွေ့ပါ", Toast.LENGTH_SHORT).show()
            return
        }

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(12), dp(20), dp(8))
        }
        val inputs = mutableMapOf<String, EditText>()
        for (spk in found) {
            val tv = TextView(this).apply { text = "$spk နေရာတွင် ထည့်မည့်နာမည်:" }
            val et = EditText(this).apply { hint = spk }
            container.addView(tv)
            container.addView(et)
            inputs[spk] = et
        }

        AlertDialog.Builder(this)
            .setTitle("Speaker နာမည် ပြောင်းရန်")
            .setView(container)
            .setPositiveButton("ပြောင်းမည်") { _, _ ->
                var updated = rawTranscript
                for ((spk, et) in inputs) {
                    val newName = et.text.toString().trim()
                    if (newName.isNotEmpty()) {
                        updated = updated.replace("$spk:", "$newName:")
                    }
                }
                rawTranscript = updated
                TranscriptionState.rawTranscript = updated
                if (!showingAiTab) resultEdit.setText(rawTranscript)
                saveCurrentToHistory()
                Toast.makeText(this, "Speaker နာမည် ပြောင်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
            }
            .setNegativeButton("ပယ်ဖျက်မည်", null)
            .show()
    }

    private fun saveCurrentToHistory() {
        if (showingAiTab) {
            aiResultText = resultEdit.text.toString()
            TranscriptionState.aiResultText = aiResultText
        } else {
            rawTranscript = resultEdit.text.toString()
            TranscriptionState.rawTranscript = rawTranscript
        }
        if (rawTranscript.isBlank() && aiResultText.isBlank()) {
            Toast.makeText(this, "သိမ်းရန် စာသား မရှိသေးပါ", Toast.LENGTH_SHORT).show()
            return
        }
        if (currentRecordId == 0L) currentRecordId = System.currentTimeMillis()
        HistoryStore.saveOrUpdate(
            this,
            HistoryItem(
                id = currentRecordId,
                title = currentTitle,
                date = HistoryStore.nowFormatted(),
                rawText = rawTranscript,
                aiText = aiResultText,
                audioUri = currentAudioUri?.toString() ?: ""
            )
        )
        Toast.makeText(this, "History ထဲ သိမ်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
    }

    // =========================================================================
    // History & Search Dialog
    // =========================================================================
    private fun showHistoryDialog() {
        val allItems = HistoryStore.loadAll(this)
        if (allItems.isEmpty()) {
            Toast.makeText(this, "သိမ်းထားသော မှတ်တမ်း မရှိသေးပါ", Toast.LENGTH_SHORT).show()
            return
        }

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(10), dp(16), dp(8))
        }
        val searchBox = EditText(this).apply { hint = "စာလုံးဖြင့် ရှာဖွေရန်..." }
        val listView = ListView(this)
        layout.addView(searchBox)
        layout.addView(listView)

        val filtered = allItems.toMutableList()
        val adapter = ArrayAdapter<String>(this, android.R.layout.simple_list_item_1, mutableListOf())
        fun refreshList(q: String) {
            filtered.clear()
            val query = q.trim().lowercase()
            for (it in allItems) {
                if (query.isEmpty() ||
                    it.title.lowercase().contains(query) ||
                    it.rawText.lowercase().contains(query) ||
                    it.aiText.lowercase().contains(query)
                ) {
                    filtered.add(it)
                }
            }
            adapter.clear()
            for (it in filtered) {
                val preview = it.rawText.replace("\n", " ").take(45)
                adapter.add("${it.title}\n${it.date} — $preview")
            }
            adapter.notifyDataSetChanged()
        }
        listView.adapter = adapter
        refreshList("")

        searchBox.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                refreshList(s?.toString() ?: "")
            }
            override fun afterTextChanged(s: Editable?) {}
        })

        val dialog = AlertDialog.Builder(this)
            .setTitle("History မှတ်တမ်းများ (ဖျက်လိုပါက ဖိနှိပ်ပါ)")
            .setView(layout)
            .setNegativeButton("ပိတ်မည်", null)
            .create()

        listView.setOnItemClickListener { _, _, pos, _ ->
            val item = filtered[pos]
            currentRecordId = item.id
            currentTitle = item.title
            rawTranscript = item.rawText
            aiResultText = item.aiText
            TranscriptionState.currentRecordId = item.id
            TranscriptionState.currentTitle = item.title
            TranscriptionState.rawTranscript = item.rawText
            TranscriptionState.aiResultText = item.aiText
            TranscriptionState.currentAudioUri = item.audioUri
            showingAiTab = false
            resultEdit.setText(rawTranscript)
            updateTabStyles()
            if (item.audioUri.isNotEmpty()) {
                setupAudioPlayer(Uri.parse(item.audioUri))
            } else {
                releasePlayer()
                playerCard.visibility = View.GONE
            }
            statusText.text = "History ဖွင့်ထားသည်: ${item.title}"
            dialog.dismiss()
        }

        listView.setOnItemLongClickListener { _, _, pos, _ ->
            val item = filtered[pos]
            AlertDialog.Builder(this)
                .setTitle("ဖျက်မည်လား?")
                .setMessage(item.title)
                .setPositiveButton("ဖျက်မည်") { _, _ ->
                    HistoryStore.delete(this, item.id)
                    allItems.removeAll { it.id == item.id }
                    refreshList(searchBox.text.toString())
                }
                .setNegativeButton("မဖျက်ပါ", null)
                .show()
            true
        }

        dialog.show()
    }

    // =========================================================================
    // Export (.txt / .srt) & Direct Share
    // =========================================================================
    private fun showExportMenu() {
        val currentText = resultEdit.text.toString().trim()
        if (currentText.isEmpty()) {
            Toast.makeText(this, "Export ထုတ်ရန် စာသား မရှိသေးပါ", Toast.LENGTH_SHORT).show()
            return
        }
        val opts = arrayOf(
            "၁။ တခြား App သို့ တိုက်ရိုက် Share မည်",
            "၂။ .txt ဖိုင်အဖြစ် သိမ်းမည်",
            "၃။ .srt (Subtitle ဖိုင်) အဖြစ် သိမ်းမည်"
        )
        AlertDialog.Builder(this)
            .setTitle("Export / Share")
            .setItems(opts) { _, which ->
                when (which) {
                    0 -> {
                        val share = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_SUBJECT, currentTitle)
                            putExtra(Intent.EXTRA_TEXT, currentText)
                        }
                        startActivity(Intent.createChooser(share, "Share Myanmar Text"))
                    }
                    1 -> {
                        pendingExportContent = currentText
                        createTxtLauncher.launch("${currentTitle.substringBeforeLast('.')}.txt")
                    }
                    2 -> {
                        val src = if (!showingAiTab) currentText else rawTranscript
                        pendingExportContent = buildSrtContent(src)
                        createSrtLauncher.launch("${currentTitle.substringBeforeLast('.')}.srt")
                    }
                }
            }
            .show()
    }

    private fun buildSrtContent(text: String): String {
        val regex = Regex("\\[(\\d{2}):(\\d{2})\\]\\s*(.*)")
        val lines = text.lines().mapNotNull { line ->
            val m = regex.find(line.trim())
            if (m != null) {
                val sec = m.groupValues[1].toInt() * 60 + m.groupValues[2].toInt()
                Pair(sec, m.groupValues[3].trim())
            } else null
        }
        if (lines.isEmpty()) {
            return "1\n00:00:00,000 --> 00:00:10,000\n$text\n"
        }
        fun fmtSrt(sec: Int): String {
            val h = sec / 3600
            val m = (sec % 3600) / 60
            val s = sec % 60
            return String.format("%02d:%02d:%02d,000", h, m, s)
        }
        val sb = StringBuilder()
        for (i in lines.indices) {
            val start = lines[i].first
            val end = if (i + 1 < lines.size) maxOf(start + 1, lines[i + 1].first) else start + 5
            sb.append("${i + 1}\n${fmtSrt(start)} --> ${fmtSrt(end)}\n${lines[i].second}\n\n")
        }
        return sb.toString()
    }

    private fun writeTextToUri(uri: Uri, content: String) {
        try {
            contentResolver.openOutputStream(uri)?.use { os ->
                os.write(content.toByteArray(Charsets.UTF_8))
            }
            Toast.makeText(this, "ဖိုင် သိမ်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
        } catch (t: Throwable) {
            Toast.makeText(this, "ဖိုင်သိမ်းမရပါ: ${t.message}", Toast.LENGTH_LONG).show()
        }
    }

    // =========================================================================
    // Gemini AI (gemini-3.5-flash-lite + Custom Prompts)
    // =========================================================================
    private fun getSavedApiKey(): String =
        getSharedPreferences(prefsName, Context.MODE_PRIVATE).getString("gemini_api_key", "")?.trim() ?: ""

    private fun getSavedModel(): String =
        getSharedPreferences(prefsName, Context.MODE_PRIVATE)
            .getString("gemini_model", "gemini-3.5-flash-lite")?.trim().orEmpty()
            .ifEmpty { "gemini-3.5-flash-lite" }

    private fun showApiKeyDialog() {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(12), dp(20), dp(8))
        }
        val keyInput = EditText(this).apply {
            hint = "Gemini API Key (AIza...)"
            inputType = InputType.TYPE_CLASS_TEXT
            setText(getSavedApiKey())
        }
        val modelLabel = TextView(this).apply {
            text = "Gemini Model Name:"
            setPadding(0, dp(10), 0, dp(4))
        }
        val modelInput = EditText(this).apply {
            hint = "gemini-3.5-flash-lite"
            inputType = InputType.TYPE_CLASS_TEXT
            setText(getSavedModel())
        }
        box.addView(keyInput)
        box.addView(modelLabel)
        box.addView(modelInput)

        AlertDialog.Builder(this)
            .setTitle("Gemini API Settings")
            .setMessage("အသံဖိုင် Upload မတင်ဘဲ စာသားသက်သက်သာ ပို့ပါမည်။")
            .setView(box)
            .setPositiveButton("သိမ်းမည်") { _, _ ->
                getSharedPreferences(prefsName, Context.MODE_PRIVATE).edit()
                    .putString("gemini_api_key", keyInput.text.toString().trim())
                    .putString("gemini_model", modelInput.text.toString().trim().ifEmpty { "gemini-3.5-flash-lite" })
                    .apply()
                Toast.makeText(this, "သိမ်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
            }
            .setNegativeButton("ပယ်ဖျက်မည်", null)
            .show()
    }

    private fun loadCustomPrompts(): MutableList<Pair<String, String>> {
        val raw = getSharedPreferences(prefsName, Context.MODE_PRIVATE).getString("custom_prompts", "[]") ?: "[]"
        val list = mutableListOf<Pair<String, String>>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                list.add(Pair(o.getString("name"), o.getString("prompt")))
            }
        } catch (_: Throwable) {}
        return list
    }

    private fun saveCustomPrompts(list: List<Pair<String, String>>) {
        val arr = JSONArray()
        for ((n, p) in list) {
            arr.put(JSONObject().put("name", n).put("prompt", p))
        }
        getSharedPreferences(prefsName, Context.MODE_PRIVATE).edit()
            .putString("custom_prompts", arr.toString()).apply()
    }

    private fun showAddCustomPromptDialog() {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(12), dp(20), dp(8))
        }
        val nameEt = EditText(this).apply { hint = "ခေါင်းစဉ် (ဥပမာ - English ဘာသာပြန်)" }
        val promptEt = EditText(this).apply {
            hint = "AI ကို ခိုင်းမည့် ညွှန်ကြားချက် (Prompt)"
            minLines = 3
        }
        box.addView(nameEt)
        box.addView(promptEt)

        AlertDialog.Builder(this)
            .setTitle("Custom AI Prompt အသစ်ထည့်ရန်")
            .setView(box)
            .setPositiveButton("သိမ်းမည်") { _, _ ->
                val n = nameEt.text.toString().trim()
                val p = promptEt.text.toString().trim()
                if (n.isNotEmpty() && p.isNotEmpty()) {
                    val list = loadCustomPrompts()
                    list.add(Pair(n, p))
                    saveCustomPrompts(list)
                    Toast.makeText(this, "Prompt အသစ် သိမ်းပြီးပါပြီ", Toast.LENGTH_SHORT).show()
                }
            }
            .setNegativeButton("ပယ်ဖျက်မည်", null)
            .show()
    }

    private fun showAiMenu() {
        val currentRaw = if (!showingAiTab) resultEdit.text.toString().trim() else rawTranscript.trim()
        if (currentRaw.isEmpty()) {
            Toast.makeText(this, "အရင်ဆုံး Audio/Video ကို စာပြောင်းပေးပါ", Toast.LENGTH_SHORT).show()
            return
        }
        rawTranscript = currentRaw
        TranscriptionState.rawTranscript = currentRaw

        val apiKey = getSavedApiKey()
        if (apiKey.isEmpty()) {
            Toast.makeText(this, "Gemini API Key အရင်ထည့်ပေးပါ", Toast.LENGTH_SHORT).show()
            showApiKeyDialog()
            return
        }

        val customs = loadCustomPrompts()
        val items = mutableListOf(
            "၁။ စာလုံးပေါင်းနှင့် English စကားလုံး ပြန်ပြင်မည်",
            "၂။ Summary & Meeting Minutes ထုတ်မည်",
            "၃။ နှစ်ခုလုံး လုပ်မည် (စာပြင် + Meeting Minutes)"
        )
        for ((name, _) in customs) items.add("★ $name")
        items.add("+ Custom Prompt အသစ်ထည့်မည်")

        AlertDialog.Builder(this)
            .setTitle("AI လုပ်ဆောင်ချက် ရွေးပါ (${getSavedModel()})")
            .setItems(items.toTypedArray()) { _, which ->
                when {
                    which in 0..2 -> {
                        val prompt = when (which) {
                            0 -> "အောက်ပါ မြန်မာ ASR စာသားကို မူရင်း Timestamps နှင့် Speaker နာမည်များ မပျက်စေဘဲ (၁) မြန်မာစာလုံးပေါင်း အမှားများ ပြင်ပေးပါ၊ (၂) မြန်မာအသံထွက်ဖြင့် ရေးထားသော English စကားလုံးများ (ဥပမာ - မီတင် -> Meeting, ပရောဂျက် -> Project) ကို English စာလုံးအမှန် ပြန်ပြောင်းပေးပါ။ ပြင်ပြီးသား စာသားကိုသာ ပြန်ထုတ်ပေးပါ:\n\n$rawTranscript"
                            1 -> "အောက်ပါ Meeting စာသားကို ဖတ်ပြီး မြန်မာဘာသာဖြင့် သပ်သပ်ရပ်ရပ် (၁) အကျဉ်းချုပ် (Summary)၊ (၂) အဓိက ဆွေးနွေးချက်များ (Key Points)၊ (၃) ဆုံးဖြတ်ချက်များ (Decisions) နှင့် (၄) ဆက်လက်လုပ်ဆောင်ရန်များ (Action Items) ခေါင်းစဉ်ခွဲ၍ Meeting Minutes ထုတ်ပေးပါ:\n\n$rawTranscript"
                            else -> "အောက်ပါ မြန်မာ ASR စာသားကို (က) ဦးစွာ မြန်မာဘာသာဖြင့် Summary နှင့် Meeting Minutes (Key Points, Decisions, Action Items) ထုတ်ပေးပါ၊ (ခ) ထို့နောက် အောက်ဘက်တွင် မူရင်း Timestamps/Speaker များအတိုင်း စာလုံးပေါင်းနှင့် English စကားလုံးများ ပြန်ပြင်ထားသော စာသားအပြည့်အစုံကို ဖော်ပြပေးပါ:\n\n$rawTranscript"
                        }
                        runGeminiPrompt(apiKey, prompt)
                    }
                    which < 3 + customs.size -> {
                        val customPrompt = customs[which - 3].second
                        runGeminiPrompt(apiKey, "$customPrompt\n\n$rawTranscript")
                    }
                    else -> showAddCustomPromptDialog()
                }
            }
            .show()
    }

    private fun runGeminiPrompt(apiKey: String, prompt: String) {
        aiBtn.isEnabled = false
        askAiBtn.isEnabled = false
        setPickEnabled(false)
        statusText.text = "AI (${getSavedModel()}) ဖြင့် လုပ်ဆောင်နေပါသည်..."

        scope.launch {
            try {
                val output = withContext(Dispatchers.IO) {
                    callGeminiApi(apiKey, getSavedModel(), prompt)
                }
                aiResultText = output
                TranscriptionState.aiResultText = output
                showingAiTab = true
                resultEdit.setText(aiResultText)
                updateTabStyles()
                saveCurrentToHistory()
                statusText.text = "AI ရလဒ် ထုတ်ပြီးပါပြီ"
            } catch (t: Throwable) {
                statusText.text = "AI Error: ${t.message}"
            } finally {
                aiBtn.isEnabled = true
                askAiBtn.isEnabled = true
                setPickEnabled(!TranscriptionState.isRunning)
            }
        }
    }

    private fun callGeminiApi(apiKey: String, model: String, prompt: String): String {
        val url = URL("https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent?key=$apiKey")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            setRequestProperty("Content-Type", "application/json; charset=UTF-8")
            connectTimeout = 20000
            readTimeout = 90000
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

        OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(bodyJson.toString()) }

        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val respText = BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
        conn.disconnect()

        if (code !in 200..299) {
            throw RuntimeException("HTTP $code: ${respText.take(220)}")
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

    override fun onDestroy() {
        super.onDestroy()
        TranscriptionState.onUpdate = null
        releasePlayer()
        scope.cancel()
    }
}
''')

# ==============================================================================
# 6. Export freococo/myanmar_asr to Pure ONNX (Mel + CMVN + Conformer + Argmax)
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
