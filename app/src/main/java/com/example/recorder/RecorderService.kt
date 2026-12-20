package com.example.recorder

import android.app.Activity
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.widget.Toast
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Запись звука любого приложения без потерь во временный WAV, затем ffmpeg переводит в выбранный формат. */
class RecorderService : Service() {
    private var projection: MediaProjection? = null
    private var record: AudioRecord? = null
    private var worker: Thread? = null
    @Volatile private var running = false
    private var cfg = Cfg()
    private var tree: Uri? = null
    private var wav: File? = null
    private var sampleRate = 48000
    private var useFloat = false
    private val channels = 2
    private val channelMask = AudioFormat.CHANNEL_IN_STEREO

    override fun onBind(i: Intent?): IBinder? = null

    override fun onCreate() { super.onCreate(); AppLog.init(this) }

    private fun buildRecord(c: AudioPlaybackCaptureConfiguration, rate: Int, float: Boolean): AudioRecord? = try {
        val enc = if (float) AudioFormat.ENCODING_PCM_FLOAT else AudioFormat.ENCODING_PCM_16BIT
        val min = AudioRecord.getMinBufferSize(rate, channelMask, enc)
        if (min <= 0) null else {
            val r = AudioRecord.Builder().setAudioPlaybackCaptureConfig(c)
                .setAudioFormat(AudioFormat.Builder().setEncoding(enc).setSampleRate(rate).setChannelMask(channelMask).build())
                .setBufferSizeInBytes(min * 4).build()
            if (r.state == AudioRecord.STATE_INITIALIZED) r else { r.release(); null }
        }
    } catch (e: Exception) { null }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop") { stopRecording(); return START_NOT_STICKY }
        startForeground(1, FileIo.notification(this, "rec", "Идёт запись звука", "", RecorderService::class.java), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        try { setup(intent!!) } catch (e: Exception) { fail(e.message ?: "ошибка") }
        return START_NOT_STICKY
    }

    private fun fail(msg: String) {
        Handler(Looper.getMainLooper()).post { Toast.makeText(this, "Не удалось начать запись: $msg", Toast.LENGTH_LONG).show() }
        AppLog.e("Не удалось начать запись звука: $msg")
        RecState.message = "Ошибка: $msg"; RecState.phase = "idle"
        release(); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
    }

    private fun release() {
        try { record?.stop() } catch (_: Exception) { }
        try { record?.release() } catch (_: Exception) { }
        try { projection?.stop() } catch (_: Exception) { }
        record = null; projection = null
    }

    @Suppress("DEPRECATION")
    private fun setup(intent: Intent) {
        val code = intent.getIntExtra("code", Activity.RESULT_CANCELED)
        val data = intent.getParcelableExtra<Intent>("data")!!
        tree = Uri.parse(intent.getStringExtra("tree"))
        cfg = Cfg.fromJson(intent.getStringExtra("cfg")!!)
        projection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(code, data)
        projection!!.registerCallback(object : MediaProjection.Callback() {}, Handler(Looper.getMainLooper()))
        val pc = AudioPlaybackCaptureConfiguration.Builder(projection!!)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA).addMatchingUsage(AudioAttributes.USAGE_GAME)
            .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN).build()
        val attempts = when {
            cfg.bits >= 32 -> listOf(96000 to true, 48000 to true, 48000 to false)
            cfg.bits > 16 -> listOf(48000 to true, 48000 to false)
            else -> listOf(48000 to false)
        }
        for ((rate, fl) in attempts) {
            record = buildRecord(pc, rate, fl)
            if (record != null) { sampleRate = rate; useFloat = fl; break }
        }
        if (record == null) throw IllegalStateException("захват звука недоступен на этом устройстве")
        val f = File(cacheDir, "rec_${Core.stamp()}.wav"); wav = f
        running = true; RecState.phase = "recording"
        record!!.startRecording()
        worker = Thread { writeLoop(f) }.also { it.start() }
    }

    private fun writeLoop(f: File) {
        val buf = ByteArray(16384)
        var total = 0L
        f.outputStream().use { out ->
            out.write(ByteArray(44))
            while (running) {
                val n = record!!.read(buf, 0, buf.size)
                if (n > 0) { out.write(buf, 0, n); total += n }
            }
        }
        RandomAccessFile(f, "rw").use { it.seek(0); it.write(wavHeader(total)) }
    }

    private fun wavHeader(len: Long): ByteArray {
        val bytes = if (useFloat) 4 else 2
        return ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray()); putInt((36 + len).toInt()); put("WAVE".toByteArray()); put("fmt ".toByteArray())
            putInt(16); putShort((if (useFloat) 3 else 1).toShort()); putShort(channels.toShort())
            putInt(sampleRate); putInt(sampleRate * channels * bytes)
            putShort((channels * bytes).toShort()); putShort((bytes * 8).toShort())
            put("data".toByteArray()); putInt(len.toInt())
        }.array()
    }

    private fun stopRecording() {
        if (!running) return
        running = false
        RecState.phase = "processing"; RecState.message = "Обработка и сохранение…"
        getSystemService(NotificationManager::class.java).notify(1, FileIo.notification(this, "rec", "Сохранение записи…"))
        Thread {
            try {
                worker?.join()
                release()
                Core.detectEncoders()
                val outDir = File(cacheDir, "out").apply { mkdirs() }
                val out = Core.finishAudio(wav!!, cfg, outDir, "rec_${Core.stamp()}")
                val uri = FileIo.saveToTree(this, tree!!, out)
                RecState.lastUri = uri; RecState.lastName = out.name
                val notes = Core.fallbackNotes(cfg, false)
                RecState.message = "Сохранено: ${out.name}" + (if (notes.isEmpty()) "" else "\nЗамена: " + notes.joinToString("; "))
                out.delete()
            } catch (e: Throwable) {
                AppLog.e("Не удалось сохранить запись звука", e)
                RecState.message = "Ошибка: ${e.message}"
            } finally {
                wav?.delete()
                RecState.phase = "idle"
                stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
            }
        }.start()
    }

    override fun onDestroy() { running = false; release(); super.onDestroy() }
}
