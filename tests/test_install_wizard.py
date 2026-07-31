"""Tests for executable detection, tool greying, the catalog, and the wizard."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Button

from src.models import MenuItem
from src.screens.install_wizard import InstallWizardScreen
from src.screens.menu import default_main_menu
from src.services.tool_catalog import Install, catalog_from_items, package_for
from src.utils.paths import extract_executable, is_command_available
from src.widgets.menu_grid import MenuGrid
from src.widgets.setting_row import CycleRow


class TestExtractExecutable:
    def test_plain(self):
        assert extract_executable("htop") == "htop"

    def test_strips_sudo(self):
        assert extract_executable("sudo nmtui") == "nmtui"

    def test_strips_env_assignment(self):
        assert extract_executable("DEMO=1 sudo bettercap") == "bettercap"

    def test_unwraps_bash_c(self):
        assert extract_executable('bash -c "hackrf_info | less"') == "hackrf_info"
        assert extract_executable('bash -c "df -h; lsblk"') == "df"

    def test_args_ignored(self):
        assert extract_executable("rtl_power -f 433M:435M:1k") == "rtl_power"

    def test_absolute_path(self):
        assert extract_executable("/usr/bin/python3 x.py") == "/usr/bin/python3"

    def test_undeterminable(self):
        assert extract_executable("") is None
        assert extract_executable('echo "unterminated') is None


class TestAvailability:
    def test_present_tool(self):
        assert is_command_available("sh") is True
        assert is_command_available("sudo sh -c 'true'") is True

    def test_missing_tool(self):
        assert is_command_available("not_a_real_cmd_xyz_123") is False

    def test_undeterminable_is_available(self):
        # Don't hide things we can't parse.
        assert is_command_available("") is True


class TestCatalog:
    def test_package_for_known_and_default(self):
        assert package_for("rtl_433") == "rtl-433"
        assert package_for("msfconsole") == "metasploit-framework"
        assert package_for("nmap") == "nmap"  # default = binary

    def test_catalog_from_real_menu(self):
        cat = catalog_from_items(default_main_menu())
        cats = {name for name, _ in cat}
        assert {"Radio / SDR", "Exploitation", "Net Tools", "DNS"} <= cats
        # Exploitation maps its binary to the right package. (metasploit used to
        # be the example here; it left the toolkit when the Kali repo went.)
        exploit = dict(cat)["Exploitation"]
        ss = next(t for t in exploit if t.binary == "searchsploit")
        assert ss.package == "exploitdb"
        # Net Tools maps ifconfig/netstat to the net-tools package.
        nettools = dict(cat)["Net Tools"]
        ifc = next(t for t in nettools if t.binary == "ifconfig")
        assert ifc.package == "net-tools"

    def test_dedup_within_category(self):
        items = [
            MenuItem(
                id="s",
                label="S",
                type="submenu",
                items=[
                    MenuItem(id="a", label="A", type="command", exec="sh"),
                    MenuItem(id="b", label="B", type="command", exec="sudo sh"),
                ],
            ),
        ]
        ((cat_name, tools),) = catalog_from_items(items)
        assert cat_name == "S"
        assert len(tools) == 1  # both resolve to `sh`, deduped


class _Mounts(App):
    def __init__(self, screen) -> None:
        self._screen = screen
        super().__init__()

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_menugrid_badges_missing_tools_as_installable():
    items = [
        MenuItem(id="ok", label="Shell", type="command", exec="sh"),
        MenuItem(id="bad", label="Ghost", type="command", exec="not_a_real_cmd_xyz_123"),
        MenuItem(id="sub", label="Sub", type="submenu"),
    ]

    class _G(App):
        def compose(self):
            yield MenuGrid(items=items)

    async with _G().run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        ok = pilot.app.query_one("#menu-btn-ok", Button)
        bad = pilot.app.query_one("#menu-btn-bad", Button)
        sub = pilot.app.query_one("#menu-btn-sub", Button)
        assert ok.disabled is False
        # A missing tool stays TAPPABLE (install-on-demand) — dimmed + ·get badge.
        assert bad.disabled is False
        assert bad.has_class("unavailable")
        assert "·get" in str(bad.label)
        assert sub.disabled is False  # submenus never badged


@pytest.mark.asyncio
async def test_wizard_lists_missing_and_dedupes_packages():
    # Two categories; some present (sh) and missing tools.
    items = [
        MenuItem(
            id="radio",
            label="Radio",
            type="submenu",
            items=[
                MenuItem(id="x", label="Ghost1", type="command", exec="not_a_real_cmd_aaa"),
                MenuItem(id="y", label="Present", type="command", exec="sh"),
            ],
        ),
    ]
    screen = InstallWizardScreen(items=items)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        rows = list(screen.query(CycleRow))
        assert len(rows) == 1  # only the missing tool gets a toggle
        sel = screen._selected_installs()
        assert [i.spec for i in sel] == ["not_a_real_cmd_aaa"]
        # Toggle to skip -> nothing selected
        rows[0].query_one("#row-next").press()
        await pilot.pause()
        assert screen._selected_installs() == []


@pytest.mark.asyncio
async def test_wizard_all_installed_message():
    items = [
        MenuItem(
            id="s",
            label="Sys",
            type="submenu",
            items=[
                MenuItem(id="a", label="Shell", type="command", exec="sh"),
            ],
        ),
    ]
    screen = InstallWizardScreen(items=items)
    async with _Mounts(screen).run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert screen._missing == 0
        # No install button when nothing is missing.
        assert not screen.query("#btn-install")


class TestToolkit:
    def test_categories_and_unique_ids(self):
        from src.toolkit import build_explore

        cats = build_explore()
        ids = [c.id for c in cats]
        # The pentester toolkit spread the user asked for.
        assert {
            "recon",
            "dns",
            "net",
            "web",
            "passwords",
            "wifi",
            "sniff",
            "pentest",
            "forensics",
            "reversing",
            "bt",
            "radio",
            "system",
        } <= set(ids)
        # Every command button id across the whole tree is unique.
        all_ids = [t.id for c in cats for t in c.items]
        assert len(all_ids) == len(set(all_ids))
        assert len(all_ids) >= 90  # a full toolkit

    def test_dns_and_nettools_present(self):
        from src.toolkit import build_explore
        from src.utils.paths import extract_executable

        by_id = {c.id: c for c in build_explore()}

        def binaries(cat_id: str) -> set[str]:
            """The actual executables a category runs.

            Assert on these, not on labels: labels are prose for the panel
            ("ifconfig (addrs)", "arp table") and get reworded freely, which is
            what stale-failed this test. The binary is the contract.
            """
            out = set()
            for item in by_id[cat_id].items:
                exe = extract_executable(item.exec) if item.exec else None
                if exe:
                    out.add(exe.split("/")[-1])
            return out

        assert {"ifconfig", "netstat"} <= binaries("net")
        assert {"dig", "nslookup"} <= binaries("dns")
        assert "tshark" in binaries("sniff")


class TestInstallMethods:
    def test_install_for_prefers_pipx_and_go(self):
        from src.services.tool_catalog import install_for

        assert install_for("mitmproxy").kind == "pipx"
        # wfuzz is apt, not pipx: pipx builds pycurl from source and the C
        # compile fails on the deck even with libcurl headers installed.
        assert install_for("wfuzz").kind == "apt"
        # sqlmap is apt: its git tree has no setup.py/pyproject.toml, so pipx
        # cannot install it at all.
        assert install_for("sqlmap").kind == "apt"
        assert install_for("commix").spec.startswith("git+")  # latest from git
        # ffuf/gobuster are prebuilt upstream binaries, not go builds: a ~600 MB
        # Go toolchain on a 4 GB deck to build what upstream already ships as a
        # static arm64 binary is the wrong trade. bettercap needs no third source
        # at all — Debian packages it.
        ffuf = install_for("ffuf")
        assert ffuf.kind == "binary" and ffuf.bin == "ffuf"
        assert install_for("bettercap").kind == "apt"
        # No special method -> apt fallback with the mapped package.
        assert install_for("nmap") == install_for("nmap")
        assert install_for("nmap").kind == "apt" and install_for("nmap").spec == "nmap"
        assert install_for("ifconfig").spec == "net-tools"

    def test_build_install_script_groups_methods(self):
        from src.services.tool_catalog import build_install_script, install_for

        script = build_install_script(
            [install_for(b) for b in ["nmap", "ifconfig", "mitmproxy", "ffuf"]]
            + [Install("go", "example.com/x", "x")]  # keep the go branch covered
        )
        # apt batched on one line
        assert "apt-get install -y ifconfig nmap" in script or "net-tools nmap" in script
        # pipx + bootstrap
        assert "command -v pipx" in script and "pipx install mitmproxy" in script
        # go + symlink onto PATH
        assert "command -v go" in script
        assert "go install example.com/x@latest" in script
        assert "/usr/local/bin/x" in script  # go binaries get symlinked onto PATH

    def test_build_install_script_dedupes(self):
        from src.services.tool_catalog import Install, build_install_script

        script = build_install_script(
            [Install("apt", "nmap"), Install("apt", "nmap"), Install("pipx", "wfuzz")]
        )
        assert script.count("nmap") == 1


class TestPackageMapping:
    """Built-ins must resolve to the utility package that provides them."""

    def test_core_utilities_map_to_their_package_not_their_binary(self):
        from src.services.tool_catalog import package_for

        # Left unmapped these fell through to the binary-name default, so the
        # deck tried `apt-get install df` — no such package on Debian.
        assert package_for("base64") == "coreutils"
        assert package_for("df") == "coreutils"
        assert package_for("ip") == "iproute2"
        assert package_for("ss") == "iproute2"
        assert package_for("dmesg") == "util-linux"
        assert package_for("journalctl") == "systemd"
        assert package_for("ping") == "iputils-ping"

    def test_one_package_covers_several_binaries(self):
        from src.services.tool_catalog import package_for

        for pkg, bins in (
            ("coreutils", ("base64", "df", "du")),
            ("iproute2", ("ip", "ss")),
            ("util-linux", ("dmesg", "lsblk")),
            ("bind9-dnsutils", ("dig", "host", "nslookup")),
        ):
            assert {package_for(b) for b in bins} == {pkg}

    def test_renamed_debian_packages_resolve(self):
        from src.services.tool_catalog import package_for

        # These names exist but have no installation candidate on trixie.
        assert package_for("dnsutils") == "bind9-dnsutils"
        assert package_for("ipython") == "ipython3"
        assert package_for("nethack") == "nethack-console"
        assert package_for("tldr") == "tealdeer"


class TestManualInstalls:
    def test_metasploit_is_manual_and_never_scripted(self):
        from src.services.tool_catalog import build_install_script, install_for

        for binary in ("msfconsole", "msfvenom", "beef-xss"):
            assert install_for(binary).kind == "manual"
        script = build_install_script([install_for(b) for b in ("msfconsole", "nmap")])
        assert "metasploit" not in script.lower()
        assert "nmap" in script  # the rest of the batch still installs
        assert "no automated install" in script  # and it says why


class TestBinaryAliases:
    def test_debian_renamed_binaries_resolve_via_alias(self, monkeypatch):
        """An installed-but-renamed tool must not read as missing.

        Otherwise the HMI badges it ·get, offers a package that is already
        there, and then fails to launch it.
        """
        import src.services.tool_catalog as tc

        present = {"batcat", "ipython3"}
        monkeypatch.setattr(
            tc, "which", lambda n: f"/usr/bin/{n}" if n in present else None, raising=False
        )
        monkeypatch.setattr(
            "shutil.which", lambda n, *a, **k: f"/usr/bin/{n}" if n in present else None
        )

        assert tc.resolve_binary("bat") == "batcat"
        assert tc.resolve_binary("ipython") == "ipython3"
        assert tc.resolve_binary("definitely_not_a_tool_xyz") is None


class TestNoKaliDependency:
    """The deck runs Debian only; nothing may assume a Kali repository."""

    def test_rehomed_tools_have_real_install_paths(self):
        from src.services.tool_catalog import install_for

        # These came from Kali until the repo was removed. Each now has an
        # upstream path, so none of them should be marked unavailable.
        for binary, kind in (
            ("ropper", "pipx"),
            ("hash-identifier", "pipx"),
            ("wpscan", "gem"),
            ("enum4linux", "script"),
            ("searchsploit", "git"),
        ):
            got = install_for(binary)
            assert got.kind == kind, f"{binary}: expected {kind}, got {got.kind}"
            assert got.kind != "manual"

    def test_hash_identifier_resolves_via_its_pypi_name(self, monkeypatch):
        """PyPI publishes hash-identifier as "hash-id"; the binary follows."""
        import src.services.tool_catalog as tc

        monkeypatch.setattr("shutil.which", lambda n, *a, **k: "/x" if n == "hash-id" else None)
        assert tc.resolve_binary("hash-identifier") == "hash-id"

    def test_genuinely_kali_only_tools_say_so(self):
        from src.services.tool_catalog import install_for

        # No clean upstream path found; the panel must state that rather than
        # offer an install that cannot succeed.
        for binary in ("msfconsole", "beef-xss", "setoolkit"):
            assert install_for(binary).kind == "manual"
            assert "Kali-only" in install_for(binary).spec
