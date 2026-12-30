package io.github.madicen.themi

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.webkit.CookieManager
import java.io.FileNotFoundException
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** A file of Themi's (a CSV, a recipe's picture) into the place the person chose for it. */
class Save(private val context: Context) {
    /** Waits on the network: never call it on the main thread. */
    fun fetch(url: String, into: Uri): Boolean {
        val saved = try {
            val file = (URL(url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 10_000
                readTimeout = 30_000
                instanceFollowRedirects = false // the sign-in goes to Themi and nowhere else
                setRequestProperty("Cookie", CookieManager.getInstance().getCookie(url).orEmpty())
            }
            file.responseCode == HttpURLConnection.HTTP_OK && copy(file, into)
        } catch (_: IOException) {
            false
        }
        if (!saved) forget(into)
        return saved
    }

    private fun copy(file: HttpURLConnection, into: Uri): Boolean {
        val out = context.contentResolver.openOutputStream(into) ?: return false
        out.use { file.inputStream.use { from -> from.copyTo(it) } }
        return true
    }

    private fun forget(empty: Uri) {
        try {
            DocumentsContract.deleteDocument(context.contentResolver, empty)
        } catch (_: FileNotFoundException) {
            // already gone
        } catch (_: UnsupportedOperationException) {
            // that place doesn't delete: an empty file stays
        }
    }
}
