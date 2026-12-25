// In simple words: Reads the call log on an Android phone, and tells the app when the log changes.

package expo.modules.calllog

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.provider.CallLog
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/**
 * SignalHub "Google Android" signal: reads recent call-log entries and notifies JS the moment the
 * call log changes (ContentObserver), so calls reach the backend within seconds.
 */
class CallLogModule : Module() {
  private var observer: ContentObserver? = null

  private val context: Context
    get() = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "React context unavailable", null)

  private fun granted(): Boolean =
    context.checkSelfPermission(Manifest.permission.READ_CALL_LOG) == PackageManager.PERMISSION_GRANTED

  override fun definition() = ModuleDefinition {
    Name("CallLog")

    Events("onCallLogChanged")

    Function("hasPermission") { granted() }

    AsyncFunction("getCallsSince") { sinceMs: Double, limit: Int ->
      if (!granted()) {
        throw CodedException("ERR_PERMISSION", "READ_CALL_LOG permission not granted", null)
      }
      val projection = arrayOf(
        CallLog.Calls._ID,
        CallLog.Calls.NUMBER,
        CallLog.Calls.CACHED_NAME,
        CallLog.Calls.TYPE,
        CallLog.Calls.DATE,
        CallLog.Calls.DURATION
      )
      val calls = mutableListOf<Map<String, Any?>>()
      context.contentResolver.query(
        CallLog.Calls.CONTENT_URI,
        projection,
        "${CallLog.Calls.DATE} > ?",
        arrayOf(sinceMs.toLong().toString()),
        "${CallLog.Calls.DATE} DESC"
      )?.use { c ->
        while (c.moveToNext() && calls.size < limit) {
          calls.add(
            mapOf(
              "id" to c.getString(0),
              "number" to c.getString(1),
              "name" to c.getString(2),
              "type" to c.getInt(3),
              "date" to c.getLong(4).toDouble(),
              "duration" to c.getLong(5).toInt()
            )
          )
        }
      }
      calls
    }

    OnStartObserving("onCallLogChanged") {
      if (observer == null && granted()) {
        val obs = object : ContentObserver(Handler(Looper.getMainLooper())) {
          override fun onChange(selfChange: Boolean) {
            sendEvent("onCallLogChanged", mapOf("at" to System.currentTimeMillis().toDouble()))
          }
        }
        context.contentResolver.registerContentObserver(CallLog.Calls.CONTENT_URI, true, obs)
        observer = obs
      }
    }

    OnStopObserving("onCallLogChanged") { unregister() }

    OnDestroy { unregister() }
  }

  private fun unregister() {
    observer?.let { appContext.reactContext?.contentResolver?.unregisterContentObserver(it) }
    observer = null
  }
}
