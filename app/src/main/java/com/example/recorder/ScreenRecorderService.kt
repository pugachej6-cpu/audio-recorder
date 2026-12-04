package com.example.recorder

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.*
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.*
import android.widget.Toast
import androidx.documentfile.provider.DocumentFile
import java.nio.ByteBuffer
import java.text.SimpleDateFormat
import java.util.*

/** Пишет видео и аудио в один контейнер (MP4 или WebM). Дорожки добавляются из разных потоков. */
private class AvWriter(private val pfd: ParcelFileDescriptor, fmt: Int, private val expect: Int) {
    private val muxer = MediaMuxer(pfd.fileDescriptor, fmt)
    private var added = 0
    private var started = false

    private class Pend(val track: Int, val data: ByteArray, val info: MediaCodec.BufferInfo)
    private val pending = ArrayList<Pend>()

    @Synchronized fun addTrack(f: MediaFormat): Int {
        val t = muxer.addTrack(f)
        added++
        if (added == expect) {
            muxer.start(); started = true
            for (p in pending) muxer.writeSampleData(p.track, ByteBuffer.wrap(p.data), p.info)
            pending.clear()
        }
        return t
    }

    @Synchronized fun write(track: Int, buf: ByteBuffer, info: MediaCodec.BufferInfo) {
        buf.position(info.offset); buf.limit(info.offset + info.size)
        if (started) {
            muxer.writeSampleData(track, buf, info)
        } else {
            val b = ByteArray(info.size); buf.get(b)
            val ci = MediaCodec.BufferInfo(); ci.set(0, info.size, info.presentationTimeUs, info.flags)
            pending.add(Pend(track, b, ci))
        }
    }

    @Synchronized fun stop() {
        try { if (started) muxer.stop() } catch (_: Exception) {}
        try { muxer.release() } catch (_: Exception) {}
        try { pfd.close() } catch (_: Exception) {}
    }
}

class ScreenRecorderService : Service() {

    companion object { @Volatile var isRunning = false }

    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var vEnc: MediaCodec? = null
    private var aEnc: MediaCodec? = null
    private var audioRec: AudioRecord? = null
    private var writer: AvWriter? = null
    private val threads = ArrayList<Thread>()

    @Volatile private var running = false
    @Volatile private var audioDone = false
    private var withAudio = true
    private var vTrack = -1
    private var aTrack = -1
    private var t0Us = 0L
    private var lastVPts = -1L
    private var lastAPts = -1L
    private var aSamples = 0L
    private var aStartUs = 0L
    private val aInfo = MediaCodec.BufferInfo()
    private val audioRate = 48000

    override fun onBind(i: Intent?): IBinder? = null

    private fun even(x: Int) = maxOf(2, x and 1.inv())

    private fun hasEncoder(mime: String): Boolean =
        MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { ci ->
            ci.isEncoder && ci.supportedTypes.any { it.equals(mime, true) }
        }

    /** Создаёт видеокодер; если устройство не тянет размер, пробует поменьше. */
    private fun makeVideoEncoder(mime: String, w0: Int, h0: Int, fps: Int, bpp: Double): Triple<MediaCodec, Int, Int> {
        var w = w0
        var h = h0
        var last: Exception? = null
        for (attempt in 0 until 3) {
            var enc: MediaCodec? = null
            try {
                enc = MediaCodec.createEncoderByType(mime)
                val caps = enc.codecInfo.getCapabilitiesForType(mime).videoCapabilities
                val want = (w.toDouble() * h * fps * bpp).coerceIn(500_000.0, 1_500_000_000.0).toInt()
                val br = caps.bitrateRange.clamp(want)
                val f = MediaFormat.createVideoFormat(mime, w, h)
                f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                f.setInteger(MediaFormat.KEY_BIT_RATE, br)
                f.setInteger(MediaFormat.KEY_FRAME_RATE, fps)
                f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
                f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 1_000_000L / fps)
                enc.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                return Triple(enc, w, h)
            } catch (e: Exception) {
                last = e
                try { enc?.release() } catch (_: Exception) {}
                w = even(w * 2 / 3); h = even(h * 2 / 3)
            }
        }
        throw last ?: IllegalStateException("Видеокодер недоступен")
    }

    @Suppress("DEPRECATION")
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(2, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        try {
            setup(intent!!)
        } catch (e: Exception) {
            Toast.makeText(this, "Не удалось начать запись: ${e.message}", Toast.LENGTH_LONG).show()
            cleanup()
            stopSelf()
            return START_NOT_STICKY
        }
        return START_NOT_STICKY
    }

    @Suppress("DEPRECATION")
    private fun setup(intent: Intent) {
        val code = intent.getIntExtra("code", Activity.RESULT_CANCELED)
        val data = intent.getParcelableExtra<Intent>("data")!!
        val tree = Uri.parse(intent.getStringExtra("tree"))
        val quality = intent.getStringExtra("quality") ?: "max"
        val vformat = intent.getStringExtra("vformat") ?: "h264"
        val fps = intent.getIntExtra("fps", 30)
        val resShort = intent.getIntExtra("res", 0)
        val sw = intent.getIntExtra("sw", 1080)
        val sh = intent.getIntExtra("sh", 1920)
        val dpi = intent.getIntExtra("dpi", 320)
        withAudio = intent.getStringExtra("mode") != "screen"

        var fmt = vformat
        if (fmt == "h265" && !hasEncoder(MediaFormat.MIMETYPE_VIDEO_HEVC)) fmt = "h264"
        if (fmt == "vp9" && !(hasEncoder(MediaFormat.MIMETYPE_VIDEO_VP9) && hasEncoder(MediaFormat.MIMETYPE_AUDIO_OPUS))) fmt = "h264"
        val vMime = when (fmt) {
            "h265" -> MediaFormat.MIMETYPE_VIDEO_HEVC
            "vp9" -> MediaFormat.MIMETYPE_VIDEO_VP9
            else -> MediaFormat.MIMETYPE_VIDEO_AVC
        }
        val webm = fmt == "vp9"
        val aMime = if (webm) MediaFormat.MIMETYPE_AUDIO_OPUS else MediaFormat.MIMETYPE_AUDIO_AAC
        val muxFmt = if (webm) MediaMuxer.OutputFormat.MUXER_OUTPUT_WEBM else MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4
        val bpp = when (quality) { "low" -> 0.05; "medium" -> 0.08; "high" -> 0.12; else -> 0.20 }

        // стандартные разрешения задаются по короткой стороне (1080p, 720p...), пропорции экрана сохраняются
        val scale = if (resShort <= 0) 1.0 else resShort.toDouble() / minOf(sw, sh)
        val w0 = even((sw * scale).toInt())
        val h0 = even((sh * scale).toInt())

        projection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(code, data)
        projection!!.registerCallback(object : MediaProjection.Callback() {}, Handler(Looper.getMainLooper()))

        val (enc, w, h) = makeVideoEncoder(vMime, w0, h0, fps, bpp)
        vEnc = enc
        val surface = enc.createInputSurface()
        enc.start()

        if (withAudio) setupAudio(aMime, if (quality == "low") 128_000 else 192_000)

        val (ext, mime) = if (webm) "webm" to "video/webm" else "mp4" to "video/mp4"
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date())
        val file = DocumentFile.fromTreeUri(this, tree)?.createFile(mime, "rec_$stamp.$ext")
            ?: throw IllegalStateException("не удалось создать файл в выбранной папке")
        val pfd = contentResolver.openFileDescriptor(file.uri, "rw")!!
        writer = AvWriter(pfd, muxFmt, if (withAudio) 2 else 1)

        display = projection!!.createVirtualDisplay(
            "rec", w, h, dpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null)

        t0Us = System.nanoTime() / 1000
        running = true
        isRunning = true
        threads += Thread { videoLoop() }.also { it.start() }
        if (withAudio) threads += Thread { audioLoop() }.also { it.start() }
    }

    private fun setupAudio(aMime: String, bitrate: Int) {
        val cfg = AudioPlaybackCaptureConfiguration.Builder(projection!!)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
            .addMatchingUsage(AudioAttributes.USAGE_GAME)
            .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
            .build()
        val mask = AudioFormat.CHANNEL_IN_STEREO
        val enc = AudioFormat.ENCODING_PCM_16BIT
        val min = AudioRecord.getMinBufferSize(audioRate, mask, enc)
        audioRec = AudioRecord.Builder()
            .setAudioPlaybackCaptureConfig(cfg)
            .setAudioFormat(AudioFormat.Builder().setEncoding(enc).setSampleRate(audioRate).setChannelMask(mask).build())
            .setBufferSizeInBytes(min * 4)
            .build()
        if (audioRec!!.state != AudioRecord.STATE_INITIALIZED) throw IllegalStateException("захват звука недоступен")

        val f = MediaFormat.createAudioFormat(aMime, audioRate, 2)
        f.setInteger(MediaFormat.KEY_BIT_RATE, bitrate)
        if (aMime == MediaFormat.MIMETYPE_AUDIO_AAC)
            f.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 32768)
        aEnc = MediaCodec.createEncoderByType(aMime).also {
            it.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE); it.start()
        }
    }

    // ---------------- видео
    private fun videoLoop() {
        val enc = vEnc!!
        val info = MediaCodec.BufferInfo()
        var eosSent = false
        while (true) {
            if (!running && !eosSent) { try { enc.signalEndOfInputStream() } catch (_: Exception) {}; eosSent = true }
            val i = enc.dequeueOutputBuffer(info, 10_000)
            if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                vTrack = writer!!.addTrack(enc.outputFormat)
            } else if (i >= 0) {
                val ob = enc.getOutputBuffer(i)!!
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
                if (info.size > 0 && vTrack >= 0) {
                    var p = maxOf(0L, info.presentationTimeUs - t0Us)
                    if (p <= lastVPts) p = lastVPts + 1
                    lastVPts = p
                    info.presentationTimeUs = p
                    writer!!.write(vTrack, ob, info)
                }
                enc.releaseOutputBuffer(i, false)
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
            }
        }
    }

    // ---------------- аудио
    private fun audioLoop() {
        val rec = audioRec!!
        val enc = aEnc!!
        val buf = ByteArray(8192)
        aStartUs = System.nanoTime() / 1000 - t0Us
        rec.startRecording()
        var eosSent = false
        while (!audioDone) {
            if (running) {
                val n = rec.read(buf, 0, buf.size)
                if (n > 0) feedAudio(enc, buf, n)
                drainAudio(enc, 0)
            } else {
                if (!eosSent) { feedAudioEos(enc); eosSent = true }
                drainAudio(enc, 10_000)
            }
        }
    }

    private fun audioPts() = aStartUs + aSamples * 1_000_000L / audioRate

    private fun feedAudio(enc: MediaCodec, buf: ByteArray, n: Int) {
        var off = 0
        while (off < n) {
            val idx = enc.dequeueInputBuffer(10_000)
            if (idx < 0) { drainAudio(enc, 0); continue }
            val ib = enc.getInputBuffer(idx)!!
            ib.clear()
            val k = minOf(ib.remaining(), n - off)
            ib.put(buf, off, k)
            enc.queueInputBuffer(idx, 0, k, audioPts(), 0)
            aSamples += k / 4
            off += k
        }
    }

    private fun feedAudioEos(enc: MediaCodec) {
        while (true) {
            val idx = enc.dequeueInputBuffer(10_000)
            if (idx >= 0) { enc.queueInputBuffer(idx, 0, 0, audioPts(), MediaCodec.BUFFER_FLAG_END_OF_STREAM); return }
            drainAudio(enc, 0)
        }
    }

    private fun drainAudio(enc: MediaCodec, timeoutUs: Long) {
        while (true) {
            val i = enc.dequeueOutputBuffer(aInfo, timeoutUs)
            if (i == MediaCodec.INFO_TRY_AGAIN_LATER) return
            if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) { aTrack = writer!!.addTrack(enc.outputFormat); continue }
            if (i >= 0) {
                val ob = enc.getOutputBuffer(i)!!
                if (aInfo.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) aInfo.size = 0
                if (aInfo.size > 0 && aTrack >= 0) {
                    var p = maxOf(0L, aInfo.presentationTimeUs)
                    if (p <= lastAPts) p = lastAPts + 1
                    lastAPts = p
                    aInfo.presentationTimeUs = p
                    writer!!.write(aTrack, ob, aInfo)
                }
                enc.releaseOutputBuffer(i, false)
                if (aInfo.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) { audioDone = true; return }
            }
        }
    }

    private fun cleanup() {
        try { display?.release() } catch (_: Exception) {}
        try { vEnc?.stop() } catch (_: Exception) {}
        try { vEnc?.release() } catch (_: Exception) {}
        try { audioRec?.stop() } catch (_: Exception) {}
        try { audioRec?.release() } catch (_: Exception) {}
        try { aEnc?.stop() } catch (_: Exception) {}
        try { aEnc?.release() } catch (_: Exception) {}
        writer?.stop()
        try { projection?.stop() } catch (_: Exception) {}
        vEnc = null; aEnc = null; audioRec = null; writer = null; display = null; projection = null
    }

    override fun onDestroy() {
        running = false
        for (t in threads) t.join(8000)
        threads.clear()
        cleanup()
        isRunning = false
        super.onDestroy()
    }

    private fun buildNotification(): Notification {
        val ch = "screenrec"
        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(ch, "Запись экрана", NotificationManager.IMPORTANCE_LOW))
        return Notification.Builder(this, ch)
            .setContentTitle("Идёт запись экрана")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .build()
    }
}
