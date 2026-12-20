package com.example.recorder

import android.content.Context
import android.os.Build
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Журнал приложения: файл app.log во внутренней папке. Кнопки в «Настройках» копируют его и отправляют. */
object AppLog {
    private var file: File? = null
    private const val MAX = 512 * 1024L

    @Synchronized
    fun init(ctx: Context) {
        if (file != null) return
        file = File(ctx.filesDir, "app.log")
        val prev = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, e ->
            write("CRASH", "Необработанная ошибка в потоке ${t.name}\n" + e.stackTraceToString())
            prev?.uncaughtException(t, e)
        }
    }

    @Synchronized
    private fun write(level: String, msg: String) {
        val f = file ?: return
        try {
            if (f.exists() && f.length() > MAX) {
                File(f.path + ".1").delete()
                f.renameTo(File(f.path + ".1"))
            }
            val ts = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
            f.appendText("$ts $level $msg\n")
        } catch (_: Exception) { }
    }

    fun i(msg: String) = write("INFO", msg)
    fun e(msg: String) = write("ERROR", msg)
    fun e(msg: String, t: Throwable) = write("ERROR", msg + "\n" + t.stackTraceToString())

    fun tail(lines: Int = 300): String = try {
        file?.readLines()?.takeLast(lines)?.joinToString("\n") ?: ""
    } catch (_: Exception) { "" }

    fun report(build: Int): String =
        "Audio Video Recorder, сборка $build\nAndroid ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT}), " +
            "${Build.MANUFACTURER} ${Build.MODEL}\n\n--- журнал ---\n" + tail().ifBlank { "(журнал пуст)" }
}
