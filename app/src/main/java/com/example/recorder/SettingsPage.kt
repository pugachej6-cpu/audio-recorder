package com.example.recorder

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.view.View
import android.widget.ProgressBar
import androidx.core.content.FileProvider
import java.io.File

/** Вкладка «Настройки»: кнопка «Обновить приложение». */
class SettingsPage(private val host: Host) {
    private val ui = host.ui
    private val act = host.activity
    val view = ui.vbox()
    private val info = ui.text("", 15f, true)
    private val status = ui.text("", 14f)
    private val bar = ProgressBar(act, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100; visibility = View.GONE }
    private val btn = ui.button("Обновить приложение", "green", sizeSp = 18f, heightDp = 58)
    private var ready: File? = null

    private fun build(): Int = try {
        act.packageManager.getPackageInfo(act.packageName, 0).longVersionCode.toInt()
    } catch (_: Exception) { 0 }

    init {
        view.addView(ui.section("Обновление"))
        view.addView(info)
        view.addView(ui.text("Кнопка проверяет, есть ли на GitHub новая версия, скачивает её и предлагает установить поверх текущей. Ваши настройки и выбранная папка сохраняются.", 13f))
        view.addView(btn, ui.lp(MATCH, WRAP, top = 14))
        view.addView(bar, ui.lp(MATCH, WRAP, top = 8))
        view.addView(status, ui.lp(MATCH, WRAP, top = 8))
        view.addView(ui.text("Если телефон пишет, что приложение не установилось из-за другой подписи, удалите старую версию один раз и установите новую.", 12f), ui.lp(MATCH, WRAP, top = 12))
        btn.setOnClickListener { onClick() }
        view.addView(ui.section("Журнал ошибок"), ui.lp(MATCH, WRAP, top = 8))
        view.addView(ui.text("Если что-то не работает: нажмите «Скопировать журнал» и вставьте текст в сообщение — по нему сразу видно, в чём причина.", 13f))
        val copy = ui.button("Скопировать журнал", "blue")
        copy.setOnClickListener {
            (act.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager)
                .setPrimaryClip(ClipData.newPlainText("log", AppLog.report(build())))
            host.toast("Журнал скопирован")
        }
        view.addView(copy, ui.lp(MATCH, WRAP, top = 8))
        val share = ui.button("Поделиться журналом", "white")
        share.setOnClickListener {
            val i = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, AppLog.report(build()))
            act.startActivity(Intent.createChooser(i, "Журнал"))
        }
        view.addView(share, ui.lp(MATCH, WRAP, top = 6))
        refresh()
    }

    fun refresh() { info.text = "Установленная версия: сборка ${build()}" }

    private fun onClick() {
        val f = ready
        if (f != null && f.exists()) { install(f); return }
        btn.isEnabled = false; bar.visibility = View.VISIBLE; bar.progress = 0
        status.text = "Проверяю обновления…"
        Thread {
            try {
                val r = Updater.latest()
                if (r.build <= build()) {
                    host.uiThread { done("У вас последняя версия (сборка ${build()}).") }
                    return@Thread
                }
                host.uiThread { status.text = "Найдена сборка ${r.build}. Скачиваю…" }
                val dest = File(act.cacheDir, "updates/AudioVideoRecorder.apk")
                Updater.download(r, dest) { d, t ->
                    if (t > 0) host.uiThread { bar.progress = (d * 100 / t).toInt() }
                }
                host.uiThread {
                    ready = dest
                    done("Загружено." + (if (r.notes.isNotBlank()) "\n\nЧто нового:\n${r.notes}" else ""))
                    install(dest)
                }
            } catch (e: Throwable) {
                host.uiThread { done("Ошибка: ${e.message}") }
            }
        }.start()
    }

    private fun done(msg: String) { btn.isEnabled = true; bar.visibility = View.GONE; status.text = msg }

    private fun install(f: File) {
        if (!act.packageManager.canRequestPackageInstalls()) {
            status.text = "Разрешите установку из этого приложения в открывшемся окне и вернитесь сюда: нажмите «Обновить приложение» ещё раз."
            act.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${act.packageName}")))
            return
        }
        val uri = FileProvider.getUriForFile(act, "${act.packageName}.fileprovider", f)
        act.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
