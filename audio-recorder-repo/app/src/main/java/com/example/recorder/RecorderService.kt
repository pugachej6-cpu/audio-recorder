package com.example.recorder

import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.*
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.IBinder
import androidx.documentfile.provider.DocumentFile
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.text.SimpleDateFormat
import java.util.*

/** Кодирует PCM 16 бит в AAC (.m4a) или Opus (.ogg) встроенными кодеками Android. */
private class EncSink(
    ctx: Context, uri: Uri, private val mime: String,
    private val rate: Int, private val ch: Int, bitrate: Int, muxFormat: Int
) {
    private val pfd = ctx.contentResolver.openFileDescriptor(uri, "rw")!!
    private val muxer = MediaMuxer(pfd.fileDescriptor, muxFormat)
    private val codec = MediaCodec.createEncoderByType(mime)
    private val info = MediaCodec.BufferInfo()
    private var track = -1
    private var muxStarted = false
    private var samples = 0L

    init {
        val f = MediaFormat.createAudioFormat(mime, rate, ch)
        f.setInteger(MediaFormat.KEY_BIT_RATE, bitrate)
        if (mime == MediaFormat.MIMETYPE_AUDIO_AAC)
            f.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 32768)
        codec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        codec.start()
    }

    private fun us() = samples * 1_000_000L / rate

    fun write(buf: ByteArray, len: Int) {
        var off = 0
        while (off < len) {
            val idx = codec.dequeueInputBuffer(10_000)
            if (idx >= 0) {
                val ib = codec.getInputBuffer(idx)!!
                ib.clear()
                val n = minOf(ib.remaining(), len - off)
                ib.put(buf, off, n)
                codec.queueInputBuffer(idx, 0, n, us(), 0)
                samples += n / (2 * ch); off += n
            }
            drain(false)
        }
    }

    private fun drain(eos: Boolean) {
        while (true) {
            val i = codec.dequeueOutputBuffer(info, if (eos) 10_000 else 0)
            if (i == MediaCodec.INFO_TRY_AGAIN_LATER) {
                if (!eos) return else continue
            } else if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                track = muxer.addTrack(codec.outputFormat); muxer.start(); muxStarted = true
            } else if (i >= 0) {
                val ob = codec.getOutputBuffer(i)!!
                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
                if (info.size > 0 && muxStarted) {
                    ob.position(info.offset); ob.limit(info.offset + info.size)
                    muxer.writeSampleData(track, ob, info)
                }
                codec.releaseOutputBuffer(i, false)
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return
            }
        }
    }

    fun finish() {
        var sent = false
        while (!sent) {
            val idx = codec.dequeueInputBuffer(10_000)
            if (idx >= 0) {
                codec.queueInputBuffer(idx, 0, 0, us(), MediaCodec.BUFFER_FLAG_END_OF_STREAM); sent = true
            } else drain(false)
        }
        drain(true)
        try { codec.stop() } catch (_: Exception) {}
        codec.release()
        try { if (muxStarted) muxer.stop() } catch (_: Exception) {}
        muxer.release(); pfd.close()
    }
}

class RecorderService : Service() {

    companion object { @Volatile var isRunning = false }

    private var projection: MediaProjection? = null
    private var record: AudioRecord? = null
    private var worker: Thread? = null
    @Volatile private var running = false

    private var sampleRate = 48000
    private var useFloat = false
    private var format = "wav"
    private var bitrate = 256_000
    private val channels = 2
    private val channelMask = AudioFormat.CHANNEL_IN_STEREO

    override fun onBind(i: Intent?): IBinder? = null

    private fun hasEncoder(mime: String): Boolean =
        MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { ci ->
            ci.isEncoder && ci.supportedTypes.any { it.equals(mime, true) }
        }

    private fun buildRecord(cfg: AudioPlaybackCaptureConfiguration, rate: Int, float: Boolean): AudioRecord? {
        return try {
            val enc = if (float) AudioFormat.ENCODING_PCM_FLOAT else AudioFormat.ENCODING_PCM_16BIT
            val min = AudioRecord.getMinBufferSize(rate, channelMask, enc)
            if (min <= 0) return null
            val r = AudioRecord.Builder()
                .setAudioPlaybackCaptureConfig(cfg)
                .setAudioFormat(
                    AudioFormat.Builder().setEncoding(enc).setSampleRate(rate)
                        .setChannelMask(channelMask).build()
                )
                .setBufferSizeInBytes(min * 4)
                .build()
            if (r.state == AudioRecord.STATE_INITIALIZED) r else { r.release(); null }
        } catch (e: Exception) { null }
    }

    @Suppress("DEPRECATION")
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(1, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)

        val code = intent!!.getIntExtra("code", Activity.RESULT_CANCELED)
        val data = intent.getParcelableExtra<Intent>("data")!!
        val tree = Uri.parse(intent.getStringExtra("tree"))
        val quality = intent.getStringExtra("quality") ?: "max"

        // выбранный формат; если кодека нет на устройстве — откатываемся на WAV
        var fmt = intent.getStringExtra("format") ?: "wav"
        if (fmt == "aac" && !hasEncoder(MediaFormat.MIMETYPE_AUDIO_AAC)) fmt = "wav"
        if (fmt == "opus" && !hasEncoder(MediaFormat.MIMETYPE_AUDIO_OPUS)) fmt = "wav"
        format = fmt
        bitrate = when (quality) { "low" -> 128_000; "medium" -> 192_000; "high" -> 256_000; else -> 320_000 }

        val attempts: List<Pair<Int, Boolean>> = if (fmt != "wav") {
            // сжатые форматы: 16 бит; Opus умеет только 48 кГц
            listOf((if (fmt == "aac" && quality == "low") 44100 else 48000) to false)
        } else when (quality) {
            "low" -> listOf(44100 to false)
            "medium" -> listOf(48000 to false)
            "high" -> listOf(48000 to true, 48000 to false)
            else -> listOf(96000 to true, 48000 to true, 48000 to false)
        }

        projection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(code, data)
        val cfg = AudioPlaybackCaptureConfiguration.Builder(projection!!)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
            .addMatchingUsage(AudioAttributes.USAGE_GAME)
            .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
            .build()

        for ((rate, fl) in attempts) {
            record = buildRecord(cfg, rate, fl)
            if (record != null) { sampleRate = rate; useFloat = fl; break }
        }
        if (record == null) { stopSelf(); return START_NOT_STICKY }

        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date())
        val (ext, mime) = when (fmt) {
            "aac" -> "m4a" to "audio/mp4"
            "opus" -> "ogg" to "audio/ogg"
            else -> "wav" to "audio/x-wav"
        }
        val file = DocumentFile.fromTreeUri(this, tree)?.createFile(mime, "rec_$stamp.$ext")
        if (file == null) { stopSelf(); return START_NOT_STICKY }

        running = true; isRunning = true
        record!!.startRecording()
        worker = Thread { writeLoop(file.uri) }.also { it.start() }
        return START_NOT_STICKY
    }

    private fun writeLoop(uri: Uri) {
        val buf = ByteArray(16384)
        if (format == "wav") {
            val out = contentResolver.openOutputStream(uri)!!
            var total = 0L
            out.write(ByteArray(44))
            while (running) {
                val n = record!!.read(buf, 0, buf.size)
                if (n > 0) { out.write(buf, 0, n); total += n }
            }
            out.flush(); out.close()
            contentResolver.openFileDescriptor(uri, "rw")?.use { pfd ->
                FileOutputStream(pfd.fileDescriptor).channel.apply {
                    position(0); write(ByteBuffer.wrap(wavHeader(total))); close()
                }
            }
        } else {
            val mime = if (format == "aac") MediaFormat.MIMETYPE_AUDIO_AAC else MediaFormat.MIMETYPE_AUDIO_OPUS
            val mux = if (format == "aac") MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4
                      else MediaMuxer.OutputFormat.MUXER_OUTPUT_OGG
            val sink = EncSink(this, uri, mime, sampleRate, channels, bitrate, mux)
            try {
                while (running) {
                    val n = record!!.read(buf, 0, buf.size)
                    if (n > 0) sink.write(buf, n)
                }
            } finally { sink.finish() }
        }
    }

    private fun wavHeader(dataLen: Long): ByteArray {
        val bytes = if (useFloat) 4 else 2
        val fmtTag: Short = if (useFloat) 3 else 1
        return ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray()); putInt((36 + dataLen).toInt())
            put("WAVE".toByteArray()); put("fmt ".toByteArray())
            putInt(16); putShort(fmtTag); putShort(channels.toShort())
            putInt(sampleRate); putInt(sampleRate * channels * bytes)
            putShort((channels * bytes).toShort()); putShort((bytes * 8).toShort())
            put("data".toByteArray()); putInt(dataLen.toInt())
        }.array()
    }

    override fun onDestroy() {
        running = false
        worker?.join()
        try { record?.stop() } catch (_: Exception) {}
        record?.release()
        projection?.stop()
        isRunning = false
        super.onDestroy()
    }

    private fun buildNotification(): Notification {
        val ch = "rec"
        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(ch, "Запись", NotificationManager.IMPORTANCE_LOW))
        return Notification.Builder(this, ch)
            .setContentTitle("Идёт запись звука")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .build()
    }
}
