package com.example.recorder

import android.app.Activity
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaFormat
import android.media.MediaMuxer
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.widget.Toast
import org.json.JSONObject
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Запись экрана: видео аппаратным кодеком (H.264/H.265) во временный MP4, звук приложений без потерь в WAV.
 * После остановки ffmpeg собирает всё в выбранный контейнер/кодеки (и вырезает выбранную область).
 */
class ScreenRecorderService : Service() {
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var vEnc: MediaCodec? = null
    private var muxer: MediaMuxer? = null
    private var audioRec: AudioRecord? = null
    private val threads = ArrayList<Thread>()
    @Volatile private var running = false
    private var withAudio = true
    private var cfg = Cfg()
    private var tree: Uri? = null
    private var crop: Crop? = null
    private var videoFile: File? = null
    private var wavFile: File? = null
    private var t0Us = 0L
    private var aStartUs = 0L
    @Volatile private var firstVPts = -1L
    private var lastVPts = -1L
    private var useFloat = false
    private var audioRate = 48000

    override fun onBind(i: Intent?): IBinder? = null

    override fun onCreate() { super.onCreate(); AppLog.init(this) }

    private fun even(x: Int) = maxOf(2, x and 1.inv())

    private fun hasEncoder(mime: String) = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { ci ->
        ci.isEncoder && ci.supportedTypes.any { it.equals(mime, true) }
    }

    private fun makeEncoder(mime: String, w0: Int, h0: Int, fps: Int, bpp: Double): Triple<MediaCodec, Int, Int> {
        var w = w0; var h = h0
        var last: Exception? = null
        for (attempt in 0 until 3) {
            var enc: MediaCodec? = null
            try {
                enc = MediaCodec.createEncoderByType(mime)
                val caps = enc.codecInfo.getCapabilitiesForType(mime).videoCapabilities
                val want = (w.toDouble() * h * fps * bpp).coerceIn(500_000.0, 1_500_000_000.0).toInt()
                val f = MediaFormat.createVideoFormat(mime, w, h)
                f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                f.setInteger(MediaFormat.KEY_BIT_RATE, caps.bitrateRange.clamp(want))
                f.setInteger(MediaFormat.KEY_FRAME_RATE, fps)
                f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
                f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 1_000_000L / fps)
                enc.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                return Triple(enc, w, h)
            } catch (e: Exception) {
                last = e
                try { enc?.release() } catch (_: Exception) { }
                w = even(w * 2 / 3); h = even(h * 2 / 3)
            }
        }
        throw last ?: IllegalStateException("видеокодер недоступен")
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop") { stopRecording(); return START_NOT_STICKY }
        startForeground(2, FileIo.notification(this, "screenrec", "Идёт запись экрана", "", ScreenRecorderService::class.java), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        try { setup(intent!!) } catch (e: Exception) {
            Handler(Looper.getMainLooper()).post { Toast.makeText(this, "Не удалось начать запись: ${e.message}", Toast.LENGTH_LONG).show() }
            AppLog.e("Не удалось начать запись экрана", e)
            RecState.message = "Ошибка: ${e.message}"; RecState.phase = "idle"
            cleanup(); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
        }
        return START_NOT_STICKY
    }

    @Suppress("DEPRECATION")
    private fun setup(intent: Intent) {
        val code = intent.getIntExtra("code", Activity.RESULT_CANCELED)
        val data = intent.getParcelableExtra<Intent>("data")!!
        tree = Uri.parse(intent.getStringExtra("tree"))
        cfg = Cfg.fromJson(intent.getStringExtra("cfg")!!)
        withAudio = intent.getStringExtra("mode") != "video"
        val cj = intent.getStringExtra("crop") ?: ""
        crop = if (cj.isBlank()) null else JSONObject(cj).let { Crop(it.getDouble("x"), it.getDouble("y"), it.getDouble("w"), it.getDouble("h")) }
        val sw = intent.getIntExtra("sw", 1080); val sh = intent.getIntExtra("sh", 1920); val dpi = intent.getIntExtra("dpi", 320)

        // кодек захвата: H.265, если выбран и есть в телефоне, иначе H.264 (другие кодеки ffmpeg сделает после записи)
        val hevc = cfg.vcodec == "h265" && hasEncoder(MediaFormat.MIMETYPE_VIDEO_HEVC)
        val mime = if (hevc) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC
        val fps = cfg.fps.coerceIn(15, 60)
        val bpp = when { cfg.crf == 0 -> 0.25; cfg.crf <= 16 -> 0.16; cfg.crf <= 23 -> 0.10; else -> 0.06 }

        // стандартное разрешение: вписываем в рамку выбранного размера, сохраняя пропорции экрана
        var w0 = sw; var h0 = sh
        Core.RESOLUTIONS[cfg.res]?.let { (bw0, bh0) ->
            val (bw, bh) = if (sw < sh) bh0 to bw0 else bw0 to bh0
            val k = minOf(bw.toDouble() / sw, bh.toDouble() / sh)
            w0 = (sw * k).toInt(); h0 = (sh * k).toInt()
        }
        w0 = even(w0); h0 = even(h0)

        projection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(code, data)
        projection!!.registerCallback(object : MediaProjection.Callback() {}, Handler(Looper.getMainLooper()))

        val (enc, w, h) = makeEncoder(mime, w0, h0, fps, bpp)
        vEnc = enc
        val surface = enc.createInputSurface()
        enc.start()

        val stamp = Core.stamp()
        videoFile = File(cacheDir, "rec_video_$stamp.mp4")
        muxer = MediaMuxer(videoFile!!.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        if (withAudio) setupAudio(File(cacheDir, "rec_audio_$stamp.wav"))

        display = projection!!.createVirtualDisplay("rec", w, h, dpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null)
        t0Us = System.nanoTime() / 1000
        running = true
        RecState.phase = "recording"
        threads += Thread { videoLoop() }.also { it.start() }
        if (withAudio) threads += Thread { audioLoop() }.also { it.start() }
    }

    private fun setupAudio(f: File) {
        wavFile = f
        val pc = AudioPlaybackCaptureConfiguration.Builder(projection!!)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA).addMatchingUsage(AudioAttributes.USAGE_GAME)
            .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN).build()
        val attempts = when {
            cfg.bits >= 32 -> listOf(96000 to true, 48000 to true, 48000 to false)
            cfg.bits > 16 -> listOf(48000 to true, 48000 to false)
            else -> listOf(48000 to false)
        }
        for ((rate, fl) in attempts) {
            try {
                val enc = if (fl) AudioFormat.ENCODING_PCM_FLOAT else AudioFormat.ENCODING_PCM_16BIT
                val mask = AudioFormat.CHANNEL_IN_STEREO
                val min = AudioRecord.getMinBufferSize(rate, mask, enc)
                if (min <= 0) continue
                val r = AudioRecord.Builder().setAudioPlaybackCaptureConfig(pc)
                    .setAudioFormat(AudioFormat.Builder().setEncoding(enc).setSampleRate(rate).setChannelMask(mask).build())
                    .setBufferSizeInBytes(min * 4).build()
                if (r.state == AudioRecord.STATE_INITIALIZED) { audioRec = r; audioRate = rate; useFloat = fl; break } else r.release()
            } catch (_: Exception) { }
        }
        if (audioRec == null) throw IllegalStateException("захват звука недоступен на этом устройстве")
    }

    // ---------------- видео
    private fun videoLoop() {
        val enc = vEnc!!; val mux = muxer!!
        val info = MediaCodec.BufferInfo()
        var track = -1; var started = false; var eosSent = false
        while (true) {
            if (!running && !eosSent) { try { enc.signalEndOfInputStream() } catch (_: Exception) { }; eosSent = true }
            val i = enc.dequeueOutputBuffer(info, 10_000)
            if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                track = mux.addTrack(enc.outputFormat); mux.start(); started = true
            } else if (i >= 0) {
                val ob = enc.getOutputBuffer(i)!!
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
                if (info.size > 0 && started) {
                    var p = maxOf(0L, info.presentationTimeUs - t0Us)
                    if (p <= lastVPts) p = lastVPts + 1
                    lastVPts = p
                    if (firstVPts < 0) firstVPts = p
                    info.presentationTimeUs = p
                    ob.position(info.offset); ob.limit(info.offset + info.size)
                    mux.writeSampleData(track, ob, info)
                }
                enc.releaseOutputBuffer(i, false)
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
            }
        }
    }

    // ---------------- звук без потерь в WAV
    private fun audioLoop() {
        val rec = audioRec!!
        val f = wavFile!!
        val buf = ByteArray(16384)
        var total = 0L
        aStartUs = System.nanoTime() / 1000 - t0Us
        rec.startRecording()
        f.outputStream().use { out ->
            out.write(ByteArray(44))
            while (running) {
                val n = rec.read(buf, 0, buf.size)
                if (n > 0) { out.write(buf, 0, n); total += n }
            }
        }
        val bytes = if (useFloat) 4 else 2
        val hdr = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray()); putInt((36 + total).toInt()); put("WAVE".toByteArray()); put("fmt ".toByteArray())
            putInt(16); putShort((if (useFloat) 3 else 1).toShort()); putShort(2)
            putInt(audioRate); putInt(audioRate * 2 * bytes); putShort((2 * bytes).toShort()); putShort((bytes * 8).toShort())
            put("data".toByteArray()); putInt(total.toInt())
        }.array()
        RandomAccessFile(f, "rw").use { it.seek(0); it.write(hdr) }
    }

    private fun cleanup() {
        try { display?.release() } catch (_: Exception) { }
        try { vEnc?.stop() } catch (_: Exception) { }
        try { vEnc?.release() } catch (_: Exception) { }
        try { audioRec?.stop() } catch (_: Exception) { }
        try { audioRec?.release() } catch (_: Exception) { }
        try { muxer?.stop() } catch (_: Exception) { }
        try { muxer?.release() } catch (_: Exception) { }
        try { projection?.stop() } catch (_: Exception) { }
        vEnc = null; audioRec = null; muxer = null; display = null; projection = null
    }

    private fun stopRecording() {
        if (!running) return
        running = false
        RecState.phase = "processing"; RecState.message = "Обработка и сохранение… (может занять время)"
        getSystemService(NotificationManager::class.java).notify(2, FileIo.notification(this, "screenrec", "Сохранение записи…"))
        Thread {
            try {
                for (t in threads) t.join(15000)
                threads.clear()
                cleanup()
                Core.detectEncoders()
                val outDir = File(cacheDir, "out").apply { mkdirs() }
                val base = "rec_${Core.stamp()}"
                val offsetMs = if (withAudio && firstVPts >= 0) (firstVPts - aStartUs) / 1000.0 else 0.0
                val out = Core.finishVideo(videoFile!!, if (withAudio) wavFile else null, cfg, crop, offsetMs, outDir, base, cfg.bits)
                val uri = FileIo.saveToTree(this, tree!!, out)
                RecState.lastUri = uri; RecState.lastName = out.name
                val notes = Core.fallbackNotes(cfg, true)
                RecState.message = "Сохранено: ${out.name}" + (if (notes.isEmpty()) "" else "\nЗамена: " + notes.joinToString("; "))
                out.delete()
            } catch (e: Throwable) {
                AppLog.e("Не удалось сохранить запись экрана", e)
                RecState.message = "Ошибка: ${e.message}"
            } finally {
                videoFile?.delete(); wavFile?.delete()
                RecState.phase = "idle"
                stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
            }
        }.start()
    }

    override fun onDestroy() { running = false; cleanup(); super.onDestroy() }
}
