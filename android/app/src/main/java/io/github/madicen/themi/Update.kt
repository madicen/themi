package io.github.madicen.themi

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageInstaller.SessionParams
import android.widget.Toast
import androidx.core.content.IntentCompat
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * A newer app, from Themi's own address and nowhere else. Android's installer asks the person,
 * and refuses a file that isn't this app or isn't signed with the same key.
 */
class Update(private val context: Context, private val origin: String) {
    enum class Outcome { ASKED, UP_TO_DATE, NONE_THERE, FAILED }

    /** Waits on the network: never call it on the main thread. */
    fun fetch(): Outcome = try {
        val latest = get("/app/latest.json")
        when {
            latest.responseCode == HttpURLConnection.HTTP_NOT_FOUND -> Outcome.NONE_THERE
            latest.responseCode != HttpURLConnection.HTTP_OK -> Outcome.FAILED
            else -> {
                val version = Versions.latest(latest.inputStream.bufferedReader().use { it.readText() })
                when {
                    version == null -> Outcome.FAILED
                    !Versions.newer(version, BuildConfig.VERSION_NAME) -> Outcome.UP_TO_DATE
                    else -> install()
                }
            }
        }
    } catch (_: IOException) {
        Outcome.FAILED
    }

    private fun get(path: String) = (URL(origin + path).openConnection() as HttpURLConnection).apply {
        connectTimeout = 10_000
        readTimeout = 30_000
        instanceFollowRedirects = false
    }

    private fun install(): Outcome {
        val file = get("/app/themi.apk")
        if (file.responseCode != HttpURLConnection.HTTP_OK) return Outcome.FAILED
        val installer = context.packageManager.packageInstaller
        val params = SessionParams(SessionParams.MODE_FULL_INSTALL).apply { setAppPackageName(context.packageName) }
        val id = installer.createSession(params)
        try {
            installer.openSession(id).use { session ->
                session.openWrite("themi.apk", 0, file.contentLengthLong).use { out ->
                    file.inputStream.use { it.copyTo(out) }
                    session.fsync(out)
                }
                val answer = Intent(context, Answer::class.java)
                // Mutable: the installer fills in what it says.
                val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
                session.commit(PendingIntent.getBroadcast(context, id, answer, flags).intentSender)
            }
        } catch (failed: IOException) {
            installer.abandonSession(id)
            throw failed
        }
        return Outcome.ASKED
    }

    /** What the installer says: "ask the person" (its own screen, opened here), or how it went. */
    class Answer : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
                PackageInstaller.STATUS_PENDING_USER_ACTION ->
                    IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java)
                        ?.let { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                PackageInstaller.STATUS_SUCCESS, PackageInstaller.STATUS_FAILURE_ABORTED -> Unit
                else -> Toast.makeText(context, R.string.update_refused, Toast.LENGTH_LONG).show()
            }
        }
    }
}
