package dev.omalauncher.backup

import org.apache.commons.compress.archivers.tar.TarArchiveEntry
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.GZIPOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class PlayStoreMigrationTest {
    @get:Rule val tmp = TemporaryFolder()

    private class MemPrefs(
        vararg initial: Pair<String, Map<String, Any>>,
    ) : PrefsAccess {
        val store = initial.associate { (k, v) -> k to v.toMutableMap() }.toMutableMap()

        override fun read(name: String): Map<String, Any> = store[name].orEmpty().toMap()

        override fun change(
            name: String,
            remove: Set<String>,
            put: Map<String, Any>,
        ) {
            val m = store.getOrPut(name) { LinkedHashMap() }
            m -= remove
            m += put
        }
    }

    @Test
    fun exportsAndMergesLinuxWorkspaceSkippingCaches() {
        val src = tmp.newFolder("src")
        val dst = tmp.newFolder("dst")
        File(src, "arch/root/Notebook/plan.md").apply { parentFile.mkdirs() }.writeText("hello")
        File(src, "arch/root/node_modules/pkg/index.js").apply { parentFile.mkdirs() }.writeText("skip")
        File(src, "arch/root/.cache/tmp.bin").apply { parentFile.mkdirs() }.writeText("skip")
        File(src, "arch/etc/passwd").apply { parentFile.mkdirs() }.writeText("skip")
        File(dst, "arch/root/existing.txt").apply { parentFile.mkdirs() }.writeText("keep")

        val bytes =
            ByteArrayOutputStream().also {
                BackupFile.write(it, src, emptyMap(), BackupInfo(20101, "2.1.1", 1000L, setOf(BackupPart.Workspace)))
            }.toByteArray()

        val swap = BackupSwap(dst, MemPrefs())
        swap.staging.mkdirs()
        val info = BackupFile.unpack(bytes.inputStream(), swap.staging, 20101)
        assertEquals(setOf(BackupPart.Workspace), info.parts)
        swap.commit()
        assertEquals(SwapOutcome.Imported, swap.apply())

        assertEquals("hello", File(dst, "arch/root/Notebook/plan.md").readText())
        assertEquals("keep", File(dst, "arch/root/existing.txt").readText())
        assertFalse(File(dst, "arch/root/node_modules/pkg/index.js").exists())
        assertFalse(File(dst, "arch/root/.cache/tmp.bin").exists())
        assertFalse(File(dst, "arch/etc/passwd").exists())
    }

    @Test
    fun importsLegacyPlayStore122TarGzAndSelectiveParts() {
        val tarBytes =
            ByteArrayOutputStream().use { raw ->
                TarArchiveOutputStream(GZIPOutputStream(raw), "UTF-8").use { tar ->
                    fun add(
                        name: String,
                        content: String,
                    ) {
                        val b = content.toByteArray()
                        tar.putArchiveEntry(TarArchiveEntry(name).apply { size = b.size.toLong() })
                        tar.write(b)
                        tar.closeArchiveEntry()
                    }
                    add(".config/omalauncher/widgets/my-widget.owl", "widget { Text { text: \"hi\" } }")
                    add(".config/omalauncher/home/layout.toml", "columns = 4")
                    add(".config/omarchy/themes/custom/colors.toml", "accent = \"#fff\"")
                    add("root/Notebook/idea.md", "my idea")
                    add(
                        "shared_prefs/launcher.xml",
                        """<?xml version='1.0' encoding='utf-8'?><map><string name="language">de</string><boolean name="setup_done" value="true"/></map>""",
                    )
                }
                raw.toByteArray()
            }

        val dst = tmp.newFolder("dstLegacy")
        val prefs = MemPrefs()
        val swap = BackupSwap(dst, prefs)
        swap.staging.mkdirs()
        val info = BackupFile.unpack(tarBytes.inputStream(), swap.staging, 20101)
        assertTrue(BackupPart.Home in info.parts)
        assertTrue(BackupPart.Style in info.parts)
        assertTrue(BackupPart.Workspace in info.parts)
        assertTrue(BackupPart.Settings in info.parts)

        val filtered = BackupFile.filterStaging(swap.staging, setOf(BackupPart.Home, BackupPart.Workspace, BackupPart.Settings))
        assertEquals(setOf(BackupPart.Home, BackupPart.Workspace, BackupPart.Settings), filtered.parts)

        swap.commit()
        assertEquals(SwapOutcome.Imported, swap.apply())
        assertEquals("widget { Text { text: \"hi\" } }", File(dst, "widgets/my-widget.owl").readText())
        assertEquals("columns = 4", File(dst, "home/layout.toml").readText())
        assertEquals("my idea", File(dst, "arch/root/Notebook/idea.md").readText())
        assertFalse(File(dst, "themes/custom/colors.toml").exists())
        assertEquals("de", prefs.read("launcher")["language"])
        assertEquals(null, prefs.read("launcher")["setup_done"])
    }

    @Test
    fun importsLegacyZipBackup() {
        val zipBytes =
            ByteArrayOutputStream().use { raw ->
                ZipOutputStream(raw).use { zip ->
                    fun add(
                        name: String,
                        content: String,
                    ) {
                        zip.putNextEntry(ZipEntry(name))
                        zip.write(content.toByteArray())
                        zip.closeEntry()
                    }
                    add("files/style/style.toml", "theme = \"tokyo-night\"")
                    add("root-home/notes.md", "hello zip")
                }
                raw.toByteArray()
            }

        val dst = tmp.newFolder("dstZip")
        val swap = BackupSwap(dst, MemPrefs())
        swap.staging.mkdirs()
        val info = BackupFile.unpack(zipBytes.inputStream(), swap.staging, 20101)
        assertEquals(setOf(BackupPart.Style, BackupPart.Workspace), info.parts)
        swap.commit()
        assertEquals(SwapOutcome.Imported, swap.apply())
        assertEquals("theme = \"tokyo-night\"", File(dst, "style/style.toml").readText())
        assertEquals("hello zip", File(dst, "arch/root/notes.md").readText())
    }

    @Test
    fun parsesAndroidSharedPrefsXmlTypes() {
        val xml =
            """
            <?xml version='1.0' encoding='utf-8' standalone='yes' ?>
            <map>
                <string name="language">de</string>
                <boolean name="wrap" value="true" />
                <int name="count" value="7" />
                <long name="ts" value="123456789" />
                <float name="scale" value="1.5" />
                <set name="tags"><string>a</string><string>b</string></set>
            </map>
            """.trimIndent()
        val parsed = OmalauncherMigration.parseAndroidSharedPrefsXml(xml)
        assertEquals("de", parsed["language"])
        assertEquals(true, parsed["wrap"])
        assertEquals(7, parsed["count"])
        assertEquals(123456789L, parsed["ts"])
        assertEquals(1.5f, parsed["scale"])
        assertEquals(setOf("a", "b"), parsed["tags"])
    }
}
