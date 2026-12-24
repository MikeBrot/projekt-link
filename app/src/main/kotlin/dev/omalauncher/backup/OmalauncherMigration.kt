package dev.omalauncher.backup

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import androidx.annotation.WorkerThread
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.w3c.dom.Element
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import javax.xml.parsers.DocumentBuilderFactory

data class PlayStoreSource(
    val installed: Boolean,
    val versionName: String?,
    val hasRootAccess: Boolean,
    val sizes: Map<BackupPart, Long>,
) {
    val availableParts: Set<BackupPart>
        get() = sizes.filterValues { it > 0L }.keys
}

object OmalauncherMigration {
    const val PLAY_STORE_PACKAGE = "dev.omalauncher"
    private const val PLAY_STORE_DATA = "/data/user/0/$PLAY_STORE_PACKAGE"
    private const val LEGACY_VERSION_CODE = 122
    private val suCandidates = listOf("/system/bin/su", "/debug_ramdisk/su", "/sbin/su", "/system/xbin/su")
    private val selectableMigrationParts =
        listOf(
            BackupPart.Home,
            BackupPart.Style,
            BackupPart.Settings,
            BackupPart.LinuxApps,
            BackupPart.Workspace,
        )

    private fun suBinary(): String? = suCandidates.firstOrNull { File(it).canExecute() }

    @WorkerThread
    fun probePlayStore(context: Context): PlayStoreSource {
        val pkgInfo = runCatching { context.packageManager.getPackageInfo(PLAY_STORE_PACKAGE, 0) }.getOrNull()
        val installed = pkgInfo != null
        val versionName = pkgInfo?.versionName
        val su = suBinary() ?: return PlayStoreSource(installed, versionName, false, emptyMap())
        val probe = runSuText(su, "test -d $PLAY_STORE_DATA/files && echo ok", 4)
        if (probe?.trim() != "ok") {
            return PlayStoreSource(installed, versionName, false, emptyMap())
        }
        val sizeScript =
            selectableMigrationParts.joinToString("\n") { part ->
                val checks =
                    part.roots.joinToString(" ") { root ->
                        "\"$PLAY_STORE_DATA/files/$root\""
                    }
                "total=0; for p in $checks; do [ -e \"\$p\" ] && s=\$(du -sb \"\$p\" 2>/dev/null | cut -f1) && total=\$((total + \${s:-0})); done; echo \"${part.id}=\$total\""
            }
        val out = runSuText(su, sizeScript, 10).orEmpty()
        val sizes = LinkedHashMap<BackupPart, Long>()
        for (line in out.lineSequence()) {
            val idx = line.indexOf('=')
            if (idx <= 0) continue
            val id = line.substring(0, idx).trim()
            val bytes = line.substring(idx + 1).trim().toLongOrNull() ?: continue
            val part = BackupPart.entries.firstOrNull { it.id == id } ?: continue
            sizes[part] = bytes
        }
        return PlayStoreSource(true, versionName ?: "1.22", true, sizes)
    }

    @WorkerThread
    fun stageFromPlayStoreRoot(
        staging: File,
        parts: Set<BackupPart>,
        versionName: String?,
    ): BackupInfo {
        val su = suBinary() ?: throw IOException("root access unavailable")
        val wanted = parts.intersect(selectableMigrationParts.toSet())
        if (wanted.isEmpty()) throw IOException("no parts selected")
        val relPaths = LinkedHashSet<String>()
        for (root in wanted.flatMap { it.roots }) relPaths += "files/$root"
        relPaths += "shared_prefs"
        val excludes =
            BackupContents.workspaceExcluded.joinToString(" ") { dir ->
                "--exclude='$dir' --exclude='*/$dir'"
            }
        val existingScript =
            "cd $PLAY_STORE_DATA && items=''; " +
                "for p in ${relPaths.joinToString(" ") { "'$it'" }}; do [ -e \"\$p\" ] && items=\"\$items \$p\"; done; " +
                "[ -n \"\$items\" ] && tar $excludes -cf - \$items 2>/dev/null"
        val proc = ProcessBuilder(su, "-c", existingScript).start()
        val foundParts = LinkedHashSet<BackupPart>()
        val parsedPrefs = LinkedHashMap<String, Map<String, Any>>()
        try {
            TarArchiveInputStream(proc.inputStream, "UTF-8").use { tar ->
                while (true) {
                    val entry = tar.nextEntry ?: break
                    if (!entry.isFile) continue
                    val clean = entry.name.replace('\\', '/').trimStart('/').removePrefix("./")
                    if (clean.startsWith("shared_prefs/") && clean.endsWith(".xml")) {
                        val prefName = clean.removePrefix("shared_prefs/").removeSuffix(".xml")
                        val spec = BackupContents.prefs[prefName] ?: continue
                        val raw = tar.readBytes().decodeToString()
                        val values = parseAndroidSharedPrefsXml(raw).filterKeys { spec.partOf(it) in wanted }
                        if (values.isNotEmpty()) {
                            parsedPrefs[prefName] = values
                            values.keys.mapNotNull(spec::partOf).forEach(foundParts::add)
                        }
                        continue
                    }
                    val normalized = BackupContents.normalizeLegacyPath(clean) ?: continue
                    val part = BackupPart.ofFile(normalized) ?: continue
                    if (part !in wanted) continue
                    if (part == BackupPart.Workspace && entry.size > BackupContents.MAX_WORKSPACE_FILE_BYTES) continue
                    val out = File(staging, "${BackupFile.FILES}/$normalized")
                    out.parentFile?.mkdirs()
                    out.outputStream().use { tar.copyTo(it) }
                    foundParts += part
                }
            }
        } finally {
            proc.waitFor(15, TimeUnit.SECONDS)
            proc.destroyForcibly()
        }
        val finalParts = if (foundParts.isEmpty()) wanted else foundParts
        val info = BackupInfo(LEGACY_VERSION_CODE, versionName ?: "1.22 (Play Store)", System.currentTimeMillis(), finalParts)
        File(staging, BackupFile.MANIFEST).writeText(BackupFile.encodeManifest(info))
        File(staging, BackupFile.PREFS).writeText(BackupFile.encodePrefs(parsedPrefs))
        for (folder in finalParts.flatMap { it.folders }) File(staging, "${BackupFile.FILES}/$folder").mkdirs()
        return info
    }

    @WorkerThread
    fun stageFromDocumentTree(
        context: Context,
        treeUri: Uri,
        staging: File,
    ): BackupInfo {
        val rootId = DocumentsContract.getTreeDocumentId(treeUri)
        val foundParts = LinkedHashSet<BackupPart>()
        val parsedPrefs = LinkedHashMap<String, Map<String, Any>>()
        walkDocumentTree(context, treeUri, rootId, "", staging, foundParts, parsedPrefs)
        if (foundParts.isEmpty()) throw NotABackup()
        val info = BackupInfo(LEGACY_VERSION_CODE, "1.22 (Workspace / Ordner)", System.currentTimeMillis(), foundParts)
        File(staging, BackupFile.MANIFEST).writeText(BackupFile.encodeManifest(info))
        File(staging, BackupFile.PREFS).writeText(BackupFile.encodePrefs(parsedPrefs))
        for (folder in foundParts.flatMap { it.folders }) File(staging, "${BackupFile.FILES}/$folder").mkdirs()
        return info
    }

    private fun walkDocumentTree(
        context: Context,
        treeUri: Uri,
        docId: String,
        prefix: String,
        staging: File,
        foundParts: MutableSet<BackupPart>,
        parsedPrefs: MutableMap<String, Map<String, Any>>,
    ) {
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, docId)
        val projection = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE)
        context.contentResolver.query(childrenUri, projection, null, null, null)?.use { cursor ->
            while (cursor.moveToNext()) {
                val childId = cursor.getString(0) ?: continue
                val name = cursor.getString(1) ?: continue
                val mime = cursor.getString(2) ?: ""
                val size = cursor.getLong(3)
                val rel = if (prefix.isEmpty()) name else "$prefix/$name"
                if (mime == Document.MIME_TYPE_DIR) {
                    if (name in BackupContents.workspaceExcluded) continue
                    walkDocumentTree(context, treeUri, childId, rel, staging, foundParts, parsedPrefs)
                    continue
                }
                val fileUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, childId)
                val prefFile = rel.substringAfter("shared_prefs/", "")
                if (prefFile.endsWith(".xml") && '/' !in prefFile) {
                    val prefName = prefFile.removeSuffix(".xml")
                    val spec = BackupContents.prefs[prefName]
                    if (spec != null && size <= 4L shl 20) {
                        val xml = context.contentResolver.openInputStream(fileUri)?.use { it.readBytes().decodeToString() } ?: continue
                        val values = parseAndroidSharedPrefsXml(xml).filterKeys { spec.partOf(it) != null }
                        if (values.isNotEmpty()) {
                            parsedPrefs[prefName] = values
                            values.keys.mapNotNull(spec::partOf).forEach(foundParts::add)
                        }
                    }
                    continue
                }
                val normalized = BackupContents.normalizeLegacyPath(rel) ?: continue
                val part = BackupPart.ofFile(normalized) ?: continue
                if (part == BackupPart.Workspace && size > BackupContents.MAX_WORKSPACE_FILE_BYTES) continue
                val out = File(staging, "${BackupFile.FILES}/$normalized")
                out.parentFile?.mkdirs()
                context.contentResolver.openInputStream(fileUri)?.use { input ->
                    out.outputStream().use { input.copyTo(it) }
                }
                foundParts += part
            }
        }
    }

    fun parseAndroidSharedPrefsXml(xml: String): Map<String, Any> {
        val result = LinkedHashMap<String, Any>()
        val factory =
            DocumentBuilderFactory.newInstance().apply {
                runCatching { setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
            }
        val doc = runCatching { factory.newDocumentBuilder().parse(ByteArrayInputStream(xml.toByteArray(Charsets.UTF_8))) }.getOrNull() ?: return result
        val root = doc.documentElement ?: return result
        val nodes = root.childNodes
        for (i in 0 until nodes.length) {
            val elem = nodes.item(i) as? Element ?: continue
            val key = elem.getAttribute("name")
            if (key.isEmpty()) continue
            when (elem.tagName) {
                "string" -> result[key] = elem.textContent ?: ""
                "boolean" -> elem.getAttribute("value").toBooleanStrictOrNull()?.let { result[key] = it }
                "int" -> elem.getAttribute("value").toIntOrNull()?.let { result[key] = it }
                "long" -> elem.getAttribute("value").toLongOrNull()?.let { result[key] = it }
                "float" -> elem.getAttribute("value").toFloatOrNull()?.let { result[key] = it }
                "set" -> {
                    val items = LinkedHashSet<String>()
                    val kids = elem.childNodes
                    for (j in 0 until kids.length) {
                        val kid = kids.item(j) as? Element ?: continue
                        if (kid.tagName == "string") items += kid.textContent ?: ""
                    }
                    result[key] = items
                }
            }
        }
        return result
    }

    private fun runSuText(
        su: String,
        script: String,
        timeoutSeconds: Long,
    ): String? =
        runCatching {
            val proc = ProcessBuilder(su, "-c", script).redirectErrorStream(true).start()
            val text = proc.inputStream.bufferedReader().readText()
            if (proc.waitFor(timeoutSeconds, TimeUnit.SECONDS) && proc.exitValue() == 0) text else null
        }.getOrNull()
}
