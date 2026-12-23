import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib.genix import installer


class BootTests(unittest.TestCase):
    def setUp(self):
        target = tempfile.TemporaryDirectory()
        self.addCleanup(target.cleanup)
        root = Path(target.name)
        mount = patch.object(installer, "MNT", root)
        mount.start()
        self.addCleanup(mount.stop)
        self.boot = root / "boot"
        self.boot.mkdir()
        (self.boot / "vmlinuz-6.1-gentoo").write_bytes(b"kernel")
        self.image = self.boot / "initramfs-6.1-gentoo.img"

    @patch.object(installer, "chroot_cmd")
    def test_recover_missing_image(self, run):
        (self.boot / "initramfs-old.img").write_bytes(b"old")
        run.side_effect = lambda *_: self.image.write_bytes(b"image")
        installer.ensure_initramfs()
        installer.ensure_initramfs()
        run.assert_called_once_with(
            ["dracut", "--force", "/boot/initramfs-6.1-gentoo.img", "6.1-gentoo"], False
        )

    @patch.object(installer, "chroot_cmd")
    def test_empty_output(self, run):
        self.image.touch()
        with self.assertRaises(installer.InstallError):
            installer.ensure_initramfs()

    def test_menu(self):
        self.image.write_bytes(b"image")
        linux = "menuentry 'Genix' {\n linux /@/boot/vmlinuz-6.1-gentoo root=UUID=x\n"
        initrd = " initrd /@/boot/microcode.img /@/boot/initramfs-6.1-gentoo.img\n}\n"
        installer.validate_grub(linux + initrd)
        for menu in ("menuentry 'Firmware' {\n}\n", linux + "}\nmenuentry other {\n" + initrd,
                     linux + initrd.replace("6.1", "6.2")):
            with self.assertRaises(installer.InstallError):
                installer.validate_grub(menu)

    @patch.object(installer, "sync_gentoo_tree")
    @patch.object(installer, "write_portage")
    @patch.object(installer, "chroot_cmd")
    def test_kernel_prerequisites(self, run, write, sync):
        for binary, flag in [(False, "--getbinpkg=n"), (True, "--getbinpkg")]:
            run.reset_mock()
            portage = installer.portage_from_toml({}, installer.portage_settings(True), binary)
            installer.emerge_base({}, portage, True)
            commands = [call.args[0] for call in run.call_args_list if call.args[0][0] == "emerge"]
            setup, packages = commands
            for atom in ("sys-kernel/installkernel", "sys-kernel/dracut", "sys-fs/btrfs-progs"):
                self.assertIn(atom, setup)
            self.assertIn("sys-kernel/gentoo-kernel-bin", packages)
            for command in commands:
                self.assertIn(flag, command)
