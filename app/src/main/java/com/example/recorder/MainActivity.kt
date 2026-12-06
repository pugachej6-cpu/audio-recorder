package com.example.recorder

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.io.File

/** Главный экран: красный баннер, три большие закладки (Запись, Редактор, Конвертер). */
class MainActivity : Activity(), Host {
    override val ui: Ui by lazy { Ui(this) }
    override val activity: Activity get() = this
    override val folderListeners = ArrayList<() -> Unit>()

    private var tree: Uri? = null
    private val callbacks = HashMap<Int, (Int, Intent?) -> Unit>()
    private var nextCode = 100
    private var permCb: (() -> Unit)? = null
    private val handler = Handler(Looper.getMainLooper())
    private val pages = ArrayList<View>()
    private val tabs = ArrayList<Button>()
    private lateinit var record: RecordPage
    private lateinit var editor: EditorPage
    private lateinit var converter: ConverterPage
    private lateinit var settings: SettingsPage

    // ---------------- Host
    override fun treeUri() = tree
    override fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
    override fun uiThread(block: () -> Unit) = runOnUiThread { block() }
    override fun tmpDir(): File = File(cacheDir, "tmp").apply { mkdirs() }
    override fun copyToCache(uri: Uri): File = FileIo.copyToCache(this, uri, File(cacheDir, "in"))
    override fun displayName(uri: Uri): String = FileIo.displayName(this, uri)
    override fun saveToTree(f: File): Uri? = tree?.let { FileIo.saveToTree(this, it, f) }

    override fun startForResult(intent: Intent, cb: (Int, Intent?) -> Unit) {
        val code = nextCode++
        callbacks[code] = cb
        @Suppress("DEPRECATION") startActivityForResult(intent, code)
    }

    override fun pickFolder() {
        val i = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(
            Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
        startForResult(i) { res, data ->
            val u = data?.data
            if (res == RESULT_OK && u != null) {
                contentResolver.takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                getSharedPreferences("p", Context.MODE_PRIVATE).edit().putString("tree", u.toString()).apply()
                tree = u
                folderListeners.forEach { it() }
            }
        }
    }

    override fun ensurePermissions(onOk: () -> Unit) {
        val need = mutableListOf<String>()
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) need += Manifest.permission.RECORD_AUDIO
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            need += Manifest.permission.POST_NOTIFICATIONS
        if (need.isEmpty()) onOk() else { permCb = onOk; requestPermissions(need.toTypedArray(), 3) }
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        super.onRequestPermissionsResult(code, perms, res)
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) permCb?.invoke()
        else toast("Нужно разрешение на запись звука")
        permCb = null
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        super.onActivityResult(req, res, data)
        callbacks.remove(req)?.invoke(res, data)
    }

    override fun openInEditor(uri: Uri) { select(1); editor.loadUri(uri) }

    // ---------------- интерфейс
    private fun select(i: Int) {
        pages.forEachIndexed { k, p -> p.visibility = if (k == i) View.VISIBLE else View.GONE }
        tabs.forEachIndexed { k, b -> ui.skin(b, if (k == i) "yellow" else "grey", selected = false) }
    }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        tree = getSharedPreferences("p", Context.MODE_PRIVATE).getString("tree", null)?.let { Uri.parse(it) }
            ?.takeIf { u -> contentResolver.persistedUriPermissions.any { it.uri == u } }

        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(0xFFE4F2FB.toInt()) }

        // красный баннер: логотип Panacea Universal слева, золотой заголовок
        val banner = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(ui.dp(14), ui.dp(10), ui.dp(14), ui.dp(10))
            background = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(0xFFF5202F.toInt(), 0xFFB00014.toInt()))
        }
        banner.addView(ImageView(this).apply {
            setImageResource(R.drawable.panacea_logo); adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_START
        }, ui.lp(ui.dp(110), WRAP))
        banner.addView(TextView(this).apply {
            text = "Audio Video Recorder"; textSize = 25f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER
            setTextColor(0xFFFFD43B.toInt()); setShadowLayer(8f, 3f, 3f, 0xFF6B3A00.toInt())
        }, ui.lp(MATCH, WRAP))
        banner.addView(TextView(this).apply {
            text = "Запись звука и экрана  •  Нарезка видео  •  Конвертер"; textSize = 12f
            typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setTextColor(Color.WHITE)
        }, ui.lp(MATCH, WRAP))
        root.addView(banner, LinearLayout.LayoutParams(MATCH, WRAP))

        // большие закладки
        val bar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(ui.dp(6), ui.dp(8), ui.dp(6), ui.dp(4)) }
        val titles = listOf("●  Запись", "✂  Редактор", "⇄  Конвертер", "⚙  Настройки")
        titles.forEachIndexed { i, t ->
            val btn = ui.button(t, "grey", sizeSp = 12f, heightDp = 50)
            btn.setOnClickListener { select(i) }
            tabs += btn
            bar.addView(btn, ui.lp(0, WRAP, left = 2, right = 2, weight = 1f))
        }
        root.addView(bar, LinearLayout.LayoutParams(MATCH, WRAP))
        root.addView(View(this).apply { setBackgroundColor(0xFFF5A800.toInt()) }, LinearLayout.LayoutParams(MATCH, ui.dp(4)))

        record = RecordPage(this); editor = EditorPage(this); converter = ConverterPage(this); settings = SettingsPage(this)
        val frame = FrameLayout(this)
        for (v in listOf(record.view, editor.view, converter.view, settings.view)) {
            v.setPadding(ui.dp(16), ui.dp(4), ui.dp(16), ui.dp(28))
            val sv = ScrollView(this).apply { isFillViewport = true; addView(v) }
            pages += sv; frame.addView(sv, FrameLayout.LayoutParams(MATCH, MATCH))
        }
        root.addView(frame, LinearLayout.LayoutParams(MATCH, 0, 1f))
        setContentView(root)
        select(0)

        // какие кодировщики есть в ffmpeg — настройки покажут недоступное и подставят замену
        Thread {
            Core.detectEncoders()
            runOnUiThread { record.onEncodersReady(); editor.onEncodersReady(); converter.onEncodersReady() }
        }.start()
        poll()
    }

    private fun poll() {
        record.refresh()
        handler.postDelayed({ poll() }, 800)
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        if (!RecState.busy()) listOf("in", "tmp", "out", "out_editor", "out_conv").forEach { File(cacheDir, it).deleteRecursively() }
        super.onDestroy()
    }
}
