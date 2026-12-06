package com.example.recorder

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import android.webkit.MimeTypeMap
import androidx.documentfile.provider.DocumentFile
import java.io.File

/** Работа с файлами: копирование в кэш (для ffmpeg) и сохранение результата в выбранную папку. */
object FileIo {
    fun displayName(ctx: Context, uri: Uri): String {
        try {
            ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) { val n = c.getString(0); if (!n.isNullOrBlank()) return n }
            }
        } catch (_: Exception) { }
        return uri.lastPathSegment?.substringAfterLast('/') ?: "file"
    }

    private var counter = 0

    fun copyToCache(ctx: Context, uri: Uri, dir: File): File {
        dir.mkdirs()
        val name = displayName(ctx, uri).replace(Regex("[\\\\/:*?\"<>|]"), "_")
        val f = File(dir, "in${++counter}_$name")
        ctx.contentResolver.openInputStream(uri)?.use { input -> f.outputStream().use { input.copyTo(it) } }
            ?: throw FfError("не удалось открыть файл")
        return f
    }

    fun saveToTree(ctx: Context, tree: Uri, f: File): Uri? {
        val dir = DocumentFile.fromTreeUri(ctx, tree) ?: return null
        val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(f.extension.lowercase()) ?: "application/octet-stream"
        val doc = dir.createFile(mime, f.name) ?: return null
        var uri = doc.uri
        if (doc.name != f.name) {
            try { doc.renameTo(f.name); uri = dir.findFile(f.name)?.uri ?: uri } catch (_: Exception) { }
        }
        ctx.contentResolver.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } }
            ?: throw FfError("не удалось записать файл в выбранную папку")
        return uri
    }

    fun notification(ctx: Context, channel: String, title: String, text: String = ""): Notification {
        ctx.getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(channel, "Запись", NotificationManager.IMPORTANCE_LOW))
        return Notification.Builder(ctx, channel).setContentTitle(title).setContentText(text)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now).build()
    }
}
