package com.example.recorder

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.View
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.SeekBar
import android.widget.TextView
import android.widget.VideoView
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Вкладка «Редактор»: обрезать начало/конец, вырезать середину, расставить куски в любом порядке и сохранить. */
class EditorPage(private val host: Host) {
    private val ui = host.ui
    private val act = host.activity
    val view = ui.vbox()

    private var info: Media? = null
    private val clips = ArrayList<Clip>()
    private val probes = HashMap<String, Media>()
    private val uris = HashMap<String, Uri>()
    private val names = HashMap<String, String>()
    private var sel = -1
    private val handler = Handler(Looper.getMainLooper())
    private var frameJob: Runnable? = null
    private var frameToken = 0

    private val fileLabel = ui.text("Файл не выбран", 14f, true)
    private val preview = ImageView(act).apply { setBackgroundColor(0xFF202020.toInt()); scaleType = ImageView.ScaleType.FIT_CENTER }
    private val seek = SeekBar(act)
    private val timeLabel = ui.text("00:00:00.000 / 00:00:00.000", 14f, true)
    private val startEdit = timeEdit()
    private val endEdit = timeEdit()
    private val listBox = ui.vbox()
    private val totalLabel = ui.text("Итого: 00:00:00.000", 14f, true)
    private val panel = SettingsPanel(ui, showRate = false, showFps = false, showSpeed = true, prefs = host.activity.getSharedPreferences("p", android.content.Context.MODE_PRIVATE), key = "editor")
    private val modeGroup = ui.toggle(
        listOf(Triple("encode", "Точная нарезка (перекодирование)", "green"),
            Triple("copy", "Быстрая нарезка (без перекодирования)", "orange")), perRow = 1)
    private val audioOnly = CheckBox(act).apply { text = "Сохранить только звук"; textSize = 15f }
    private val progress = ProgressBar(act, null, android.R.attr.progressBarStyleHorizontal).apply { isIndeterminate = true; visibility = View.GONE }
    private val status = ui.text("", 14f)
    private val exportBtn = ui.button("Сохранить результат", "green", sizeSp = 18f, heightDp = 56)

    fun onEncodersReady() = panel.refreshAvailability()

    private fun timeEdit() = EditText(act).apply {
        setText(Core.fmtTime(0.0)); textSize = 15f; inputType = InputType.TYPE_CLASS_TEXT; setSingleLine()
    }

    private fun dur() = info?.duration ?: 0.0
    private fun pos() = seek.progress / 1000.0

    init {
        val open = ui.button("Открыть файл…", "purple")
        open.setOnClickListener { pickFile() }
        view.addView(ui.section("Файл")); view.addView(open); view.addView(fileLabel)
        view.addView(preview, ui.lp(MATCH, ui.dp(210), top = 8))
        view.addView(seek); view.addView(timeLabel)
        seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, p: Int, fromUser: Boolean) { updateTime(); if (fromUser) scheduleFrame() }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) { showFrame() }
        })
        val steps = LinearLayout(act).apply { orientation = LinearLayout.HORIZONTAL }
        for ((t, d) in listOf("−5с" to -5.0, "−1с" to -1.0, "−0.1" to -0.1, "+0.1" to 0.1, "+1с" to 1.0, "+5с" to 5.0)) {
            val b = ui.button(t, "white", sizeSp = 12f, heightDp = 40)
            b.setOnClickListener { step(d) }
            steps.addView(b, ui.lp(0, WRAP, left = 1, right = 1, weight = 1f))
        }
        view.addView(steps)

        view.addView(ui.section("Отметить участок"))
        view.addView(row(ui.text("Начало", 14f, true), startEdit, button("[ здесь", "blue") { startEdit.setText(Core.fmtTime(pos())) }))
        view.addView(row(ui.text("Конец", 14f, true), endEdit, button("здесь ]", "blue") { endEdit.setText(Core.fmtTime(pos())) }))
        view.addView(button("＋ Добавить фрагмент (Начало–Конец)", "green") { addClip() }, ui.lp(MATCH, WRAP, top = 6))
        view.addView(button("Обрезать начало (оставить с позиции)", "orange") { trimStart() }, ui.lp(MATCH, WRAP, top = 4))
        view.addView(button("Обрезать конец (оставить до позиции)", "orange") { trimEnd() }, ui.lp(MATCH, WRAP, top = 4))
        view.addView(button("✂ Вырезать середину (убрать Начало–Конец)", "red") { cutMiddle() }, ui.lp(MATCH, WRAP, top = 4))

        view.addView(ui.section("Фрагменты в порядке склейки"))
        view.addView(listBox)
        view.addView(totalLabel)
        val r1 = LinearLayout(act).apply { orientation = LinearLayout.HORIZONTAL }
        for ((t, c, f) in listOf(Triple("▲ Выше", "white", { move(-1) }), Triple("▼ Ниже", "white", { move(1) }),
            Triple("Копия", "white", { duplicate() }), Triple("Удалить", "red", { delete() }))) {
            r1.addView(button(t, c, 13f, 44) { f() }, ui.lp(0, WRAP, left = 1, right = 1, weight = 1f))
        }
        view.addView(r1, ui.lp(MATCH, WRAP, top = 6))
        view.addView(button("Очистить всё", "white") { clear() }, ui.lp(MATCH, WRAP, top = 4))
        view.addView(button("Применить время Начало/Конец к выбранному", "navy") { applyTimes() }, ui.lp(MATCH, WRAP, top = 4))
        view.addView(button("▶ Просмотр выбранного фрагмента", "blue") { play() }, ui.lp(MATCH, WRAP, top = 4))

        view.addView(ui.section("Сохранение результата"))
        view.addView(modeGroup)
        view.addView(audioOnly)
        view.addView(panel.view)
        view.addView(exportBtn, ui.lp(MATCH, WRAP, top = 14))
        view.addView(progress, ui.lp(MATCH, WRAP, top = 6))
        view.addView(status, ui.lp(MATCH, WRAP, top = 6))
        exportBtn.setOnClickListener { export() }
        val pr = LinearLayout(act).apply { orientation = LinearLayout.HORIZONTAL }
        pr.addView(button("Сохранить проект", "navy") { saveProject() }, ui.lp(0, WRAP, right = 2, weight = 1f))
        pr.addView(button("Открыть проект", "navy") { openProject() }, ui.lp(0, WRAP, left = 2, weight = 1f))
        view.addView(pr, ui.lp(MATCH, WRAP, top = 10))
        refreshList()
    }

    private fun button(text: String, color: String, size: Float = 14f, h: Int = 46, onClick: () -> Unit) =
        ui.button(text, color, sizeSp = size, heightDp = h).apply { setOnClickListener { onClick() } }

    private fun row(label: TextView, edit: EditText, b: View): LinearLayout = LinearLayout(act).apply {
        orientation = LinearLayout.HORIZONTAL; gravity = android.view.Gravity.CENTER_VERTICAL
        addView(label, ui.lp(ui.dp(64), WRAP))
        addView(edit, ui.lp(0, WRAP, weight = 1f, right = 6))
        addView(b, ui.lp(ui.dp(104), WRAP))
    }

    private fun toast(m: String) = host.toast(m)

    private fun busy(on: Boolean, msg: String = "") {
        progress.visibility = if (on) View.VISIBLE else View.GONE
        exportBtn.isEnabled = !on
        if (msg.isNotEmpty()) status.text = msg
    }

    // ---------------- открытие файла
    private fun pickFile() {
        val i = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
        host.startForResult(i) { res, data -> data?.data?.let { if (res == Activity.RESULT_OK) loadUri(it) } }
    }

    fun loadUri(uri: Uri) {
        try { act.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) { }
        busy(true, "Открываю файл…")
        Thread {
            try {
                val f = host.copyToCache(uri)
                val m = Core.probe(f.path)
                host.uiThread { setCurrent(f.path, m, uri); busy(false, "") }
            } catch (e: Throwable) { host.uiThread { busy(false, "Ошибка: ${e.message}") } }
        }.start()
    }

    private fun setCurrent(path: String, m: Media, uri: Uri) {
        probes[path] = m; uris[path] = uri; names[path] = host.displayName(uri)
        showMedia(path)
        startEdit.setText(Core.fmtTime(0.0)); endEdit.setText(Core.fmtTime(m.duration))
        seek.progress = 0; updateTime(); showFrame()
    }

    private fun showMedia(path: String) {
        val m = probes[path] ?: return
        info = m
        seek.max = (m.duration * 1000).toInt().coerceAtLeast(100)
        fileLabel.text = (names[path] ?: File(path).name) + if (!m.hasVideo) "  (аудио)" else ""
    }

    // ---------------- позиция и кадр
    private fun updateTime() { timeLabel.text = "${Core.fmtTime(pos())} / ${Core.fmtTime(dur())}" }

    private fun step(d: Double) {
        if (info == null) return
        seek.progress = (seek.progress + (d * 1000).toInt()).coerceIn(0, seek.max)
        showFrame()
    }

    private fun scheduleFrame() {
        frameJob?.let { handler.removeCallbacks(it) }
        frameJob = Runnable { showFrame() }.also { handler.postDelayed(it, 250) }
    }

    private fun showFrame() {
        val m = info ?: return
        if (!m.hasVideo) { preview.setImageDrawable(null); return }
        val tok = ++frameToken; val t = pos(); val path = m.path
        val w = 640; val h = (640.0 * m.height / maxOf(1, m.width)).toInt().coerceAtLeast(2)
        Thread {
            var bmp: Bitmap? = null
            try {
                val r = MediaMetadataRetriever()
                r.setDataSource(path)
                bmp = r.getScaledFrameAtTime((t * 1_000_000).toLong(), MediaMetadataRetriever.OPTION_CLOSEST, w, h)
                r.release()
            } catch (_: Exception) { }
            host.uiThread { if (tok == frameToken) preview.setImageBitmap(bmp) }
        }.start()
    }

    // ---------------- фрагменты
    private fun range(): Pair<Double, Double> {
        val m = info ?: throw IllegalArgumentException("Сначала откройте файл")
        val a = Core.parseTime(startEdit.text.toString())
        val b = minOf(Core.parseTime(endEdit.text.toString()), m.duration)
        if (b - a < 0.04) throw IllegalArgumentException("Конец должен быть позже начала")
        return a to b
    }

    private fun add(list: List<Clip>) {
        if (list.isEmpty()) { toast("Получился пустой участок"); return }
        clips += list; sel = clips.size - 1; refreshList()
    }

    private fun safe(block: () -> Unit) { try { block() } catch (e: Exception) { toast(e.message ?: "Ошибка") } }

    private fun addClip() = safe { val (a, b) = range(); add(listOf(Clip(info!!.path, a, b))) }
    private fun trimStart() = safe {
        val m = info ?: throw IllegalArgumentException("Сначала откройте файл")
        if (m.duration - pos() < 0.04) throw IllegalArgumentException("Позиция в самом конце: нечего оставлять")
        add(Core.trimStart(m, pos()))
    }
    private fun trimEnd() = safe {
        val m = info ?: throw IllegalArgumentException("Сначала откройте файл")
        if (pos() < 0.04) throw IllegalArgumentException("Позиция в самом начале: нечего оставлять")
        add(Core.trimEnd(m, pos()))
    }
    private fun cutMiddle() = safe { val (a, b) = range(); add(Core.cutMiddle(info!!, a, b)) }

    private fun move(d: Int) {
        if (sel < 0 || sel + d !in clips.indices) return
        val c = clips.removeAt(sel); clips.add(sel + d, c); sel += d; refreshList()
    }
    private fun duplicate() { if (sel >= 0) { clips.add(sel + 1, clips[sel].copy()); sel++; refreshList() } }
    private fun delete() { if (sel >= 0) { clips.removeAt(sel); sel = minOf(sel, clips.size - 1); refreshList() } }
    private fun clear() { clips.clear(); sel = -1; refreshList() }

    private fun applyTimes() = safe {
        if (sel < 0) throw IllegalArgumentException("Выберите фрагмент в списке")
        val a = Core.parseTime(startEdit.text.toString()); val b = Core.parseTime(endEdit.text.toString())
        if (b - a < 0.04) throw IllegalArgumentException("Конец должен быть позже начала")
        clips[sel].start = a; clips[sel].end = b; refreshList()
    }

    private fun select(i: Int) {
        sel = i
        val c = clips[i]
        if (info?.path != c.path) showMedia(c.path)
        startEdit.setText(Core.fmtTime(c.start)); endEdit.setText(Core.fmtTime(c.end))
        seek.progress = (c.start * 1000).toInt(); updateTime(); showFrame(); refreshList()
    }

    private fun refreshList() {
        listBox.removeAllViews()
        var tot = 0.0
        clips.forEachIndexed { i, c ->
            val len = c.end - c.start; tot += len
            val tv = TextView(act).apply {
                text = "${i + 1}.  ${names[c.path] ?: File(c.path).name}\n${Core.fmtTime(c.start)} → ${Core.fmtTime(c.end)}   (${Core.fmtTime(len)})"
                textSize = 14f; setTextColor(0xFF1A1A1A.toInt()); setPadding(ui.dp(12), ui.dp(8), ui.dp(12), ui.dp(8))
                background = ui.gradient(if (i == sel) 0xFFFFF07A.toInt() else 0xFFFFFFFF.toInt(),
                    if (i == sel) 0xFFFFD000.toInt() else 0xFFF1F7FC.toInt(), if (i == sel) 0xFFC99A00.toInt() else 0xFFB3CFE6.toInt(), 2, 12)
                setOnClickListener { select(i) }
            }
            listBox.addView(tv, ui.lp(MATCH, WRAP, top = 3, bottom = 3))
        }
        if (clips.isEmpty()) listBox.addView(ui.text("Список пуст. Откройте файл и добавьте фрагменты.", 13f))
        totalLabel.text = "Итого: ${Core.fmtTime(tot)}"
    }

    // ---------------- просмотр выбранного куска
    private fun play() = safe {
        val (path, a, b) = if (sel >= 0) clips[sel].let { Triple(it.path, it.start, it.end) }
        else { val (x, y) = range(); Triple(info!!.path, x, y) }
        val vv = VideoView(act)
        vv.setVideoPath(path)
        val dlg = AlertDialog.Builder(act).setView(vv).setNegativeButton("Закрыть", null).create()
        val stopper = object : Runnable {
            override fun run() {
                if (vv.currentPosition >= b * 1000) vv.pause() else handler.postDelayed(this, 100)
            }
        }
        vv.setOnPreparedListener { vv.seekTo((a * 1000).toInt()); vv.start(); handler.postDelayed(stopper, 200) }
        dlg.setOnDismissListener { handler.removeCallbacks(stopper); vv.stopPlayback() }
        dlg.show()
    }

    // ---------------- сохранение результата
    private fun export() {
        try { Core.validate(clips) } catch (e: Exception) { toast(e.message ?: ""); return }
        if (host.treeUri() == null) { toast("Сначала выберите папку для результатов"); return }
        val cfg = panel.get(); val copy = modeGroup.value == "copy"; val ao = audioOnly.isChecked
        val list = clips.map { it.copy() }
        busy(true, "Сохранение… (может занять время)")
        Thread {
            try {
                Core.detectEncoders()
                val outDir = File(host.tmpDir(), "out_editor").apply { mkdirs() }
                val f = Core.exportClips(list, outDir, cfg, copy, ao, probes, host.tmpDir())
                FileIo.saveToTree(act, host.treeUri()!!, f)
                val notes = if (copy) emptyList() else Core.fallbackNotes(cfg, !ao && list.any { probes[it.path]?.hasVideo == true })
                val name = f.name; f.delete()
                host.uiThread { busy(false, "Готово: $name" + if (notes.isEmpty()) "" else "\nЗамена: " + notes.joinToString("; ")) }
            } catch (e: Throwable) { AppLog.e("Сбой сохранения в редакторе", e); host.uiThread { busy(false, "Ошибка: ${e.message}") } }
        }.start()
    }

    // ---------------- проекты: вернуться и дорезать позже
    private fun saveProject() {
        if (clips.isEmpty()) { toast("Список фрагментов пуст"); return }
        if (host.treeUri() == null) { toast("Сначала выберите папку"); return }
        val arr = JSONArray()
        for (c in clips) arr.put(JSONObject().put("uri", uris[c.path].toString()).put("name", names[c.path] ?: "")
            .put("start", c.start).put("end", c.end))
        try {
            val f = File(host.tmpDir(), "project_${Core.stamp()}.panproj"); f.writeText(arr.toString(1))
            FileIo.saveToTree(act, host.treeUri()!!, f); f.delete()
            toast("Проект сохранён в выбранную папку")
        } catch (e: Exception) { toast("Не удалось сохранить проект: ${e.message}") }
    }

    private fun openProject() {
        val i = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
        host.startForResult(i) { res, data ->
            val u = data?.data
            if (res == Activity.RESULT_OK && u != null) {
                busy(true, "Открываю проект…")
                Thread {
                    try {
                        val arr = JSONArray(act.contentResolver.openInputStream(u)!!.bufferedReader().readText())
                        val loaded = ArrayList<Clip>(); val missing = HashSet<String>()
                        val byUri = HashMap<String, String>()
                        for (k in 0 until arr.length()) {
                            val o = arr.getJSONObject(k); val us = o.getString("uri")
                            val path = byUri.getOrPut(us) {
                                try {
                                    val uri = Uri.parse(us); val f = host.copyToCache(uri)
                                    probes[f.path] = Core.probe(f.path); uris[f.path] = uri; names[f.path] = host.displayName(uri); f.path
                                } catch (_: Exception) { "" }
                            }
                            if (path.isEmpty()) missing += o.optString("name", us) else loaded += Clip(path, o.getDouble("start"), o.getDouble("end"))
                        }
                        host.uiThread {
                            clips.clear(); clips += loaded; sel = if (loaded.isEmpty()) -1 else 0
                            loaded.firstOrNull()?.let { showMedia(it.path) }
                            refreshList()
                            busy(false, if (missing.isEmpty()) "Проект открыт" else "Не найдены файлы: " + missing.joinToString(", "))
                        }
                    } catch (e: Throwable) { host.uiThread { busy(false, "Не удалось открыть проект: ${e.message}") } }
                }.start()
            }
        }
    }
}
