package com.example.recorder

import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** Проверка и загрузка обновлений из релиза на GitHub (тот же файл, что собирает GitHub Actions). */
object Updater {
    const val REPO = "pugachej6-cpu/audio-recorder"
    private const val ASSET = "AudioVideoRecorder.apk"

    data class Release(val build: Int, val url: String, val size: Long, val sha256: String = "", val notes: String = "")

    private fun open(url: String): HttpURLConnection = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 15000; readTimeout = 30000
        setRequestProperty("User-Agent", "AudioVideoRecorder")
        setRequestProperty("Accept", "application/vnd.github+json")
        instanceFollowRedirects = true
    }

    /** Самая свежая сборка в релизе latest. В описании релиза написано «build N». */
    fun latest(): Release {
        val c = open("https://api.github.com/repos/$REPO/releases/tags/latest")
        try {
            if (c.responseCode != 200) throw FfError("GitHub ответил кодом ${c.responseCode}. Проверьте интернет и повторите.")
            val j = JSONObject(c.inputStream.bufferedReader().readText())
            val build = Regex("build\\s+(\\d+)", RegexOption.IGNORE_CASE).find(j.optString("body", ""))?.groupValues?.get(1)?.toIntOrNull()
                ?: throw FfError("в релизе не указан номер сборки")
            val assets = j.getJSONArray("assets")
            for (i in 0 until assets.length()) {
                val a = assets.getJSONObject(i)
                if (a.getString("name") == ASSET) {
                    val dg = a.optString("digest", "")
                    val sha = if (dg.startsWith("sha256:", true)) dg.substring(7).lowercase() else ""
                    val notes = j.optString("body", "").trim().lines().drop(1).joinToString("\n").trim()
                    return Release(build, a.getString("browser_download_url"), a.optLong("size", 0), sha, notes)
                }
            }
            throw FfError("в релизе нет файла $ASSET")
        } finally { c.disconnect() }
    }

    fun download(r: Release, dest: File, progress: (Long, Long) -> Unit) {
        dest.parentFile?.mkdirs()
        val c = open(r.url)
        try {
            if (c.responseCode != 200) throw FfError("не удалось скачать файл (код ${c.responseCode})")
            val total = if (c.contentLengthLong > 0) c.contentLengthLong else r.size
            var done = 0L
            val md = java.security.MessageDigest.getInstance("SHA-256")
            c.inputStream.use { input ->
                dest.outputStream().use { out ->
                    val buf = ByteArray(65536)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n); md.update(buf, 0, n); done += n; progress(done, total)
                    }
                }
            }
            if (total > 0 && done != total) { dest.delete(); throw FfError("файл скачан не полностью, повторите") }
            if (r.sha256.isNotEmpty()) {
                val hex = md.digest().joinToString("") { "%02x".format(it) }
                if (!hex.equals(r.sha256, true)) {
                    dest.delete()
                    throw FfError("контрольная сумма не совпала: файл повреждён или подменён, обновление отменено")
                }
            }
        } finally { c.disconnect() }
    }
}
