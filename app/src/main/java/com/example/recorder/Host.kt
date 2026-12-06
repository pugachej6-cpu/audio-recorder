package com.example.recorder

import android.app.Activity
import android.content.Intent
import android.net.Uri
import java.io.File

/** Что страницам нужно от главного экрана. */
interface Host {
    val ui: Ui
    val activity: Activity
    val folderListeners: MutableList<() -> Unit>
    fun treeUri(): Uri?
    fun pickFolder()
    fun startForResult(intent: Intent, cb: (Int, Intent?) -> Unit)
    fun ensurePermissions(onOk: () -> Unit)
    fun copyToCache(uri: Uri): File
    fun displayName(uri: Uri): String
    fun saveToTree(f: File): Uri?
    fun toast(msg: String)
    fun tmpDir(): File
    fun openInEditor(uri: Uri)
    fun uiThread(block: () -> Unit)
}
