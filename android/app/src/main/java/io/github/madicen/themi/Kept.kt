package io.github.madicen.themi

import android.content.Context
import androidx.core.content.edit

/** What the app keeps: where Themi is. The sign-in is the page's own cookie. */
class Kept(context: Context) {
    private val kept = context.getSharedPreferences("themi", Context.MODE_PRIVATE)

    var origin: String?
        get() = kept.getString("origin", null)
        set(value) = kept.edit { putString("origin", value) }
}
