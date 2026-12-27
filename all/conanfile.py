#!/usr/bin/python
#
# Copyright 2026 Khalil Estell and the libhal contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import subprocess
from pathlib import Path
from conan import ConanFile
from conan.tools.files import get, download, copy, chmod, replace_in_file
from conan.errors import ConanException, ConanInvalidConfiguration


class LLVMToolchainPackage(ConanFile):
    name = "llvm-toolchain"
    license = "Apache-2.0 WITH LLVM-exception"
    homepage = "https://releases.llvm.org/"
    description = "LLVM Toolchain for cross-compilation targeting various architectures"
    settings = "os", "arch", "compiler", "build_type"
    package_type = "application"
    build_policy = "missing"
    upload_policy = "skip"
    short_paths = True
    # Never fall back to a "compatible" binary. The compatibility plugin
    # re-runs package_id() for alternate cppstd values without
    # settings_target, which always yields the "upstream" variant. A cached
    # host toolchain would then be reused for a Cortex-M target.
    extension_properties = {
        "compatibility_cppstd": False,
        "compatibility_cstd": False,
    }

    options = {
        "default_arch": [True, False],
        "default_linker_script": [True, False],
        "lto": [True, False],
        "function_sections": [True, False],
        "data_sections": [True, False],
        "gc_sections": [True, False],
        "use_semihosting": [True, False],
        "keep_lto_object": [True, False],
        "skip_static_destructors": [True, False],
    }

    default_options = {
        "default_arch": True,
        "default_linker_script": True,
        "lto": True,
        "function_sections": True,
        "data_sections": True,
        "gc_sections": True,
        "use_semihosting": True,
        "keep_lto_object": True,
        "skip_static_destructors": True,
    }

    options_description = {
        "default_arch": "Automatically inject architecture-appropriate -target and -mcpu arguments into compilation flags.",
        "lto": "Enable LTO support in binaries and intermediate files (.o and .a files)",
        "keep_lto_object": "When LTO is enabled and targeting Macos, keep the merged LTO object file on disk next to the linked binary (instead of a temp file the linker deletes) so tools like dsymutil can extract debug info from the final binary.",
        "default_linker_script": "Automatically specify what the default linker script in order to allow projects without a linker script to link without error. If the user specifies their own linker script(s) via the -T argument, that default linker script will be ignored and the supplied linker script(s) will be used. Disabling this flag is not necessary when building applications with custom linker scripts. Only use this if you have multiple custom linker scripts and a default linker script you'd like to override against the supplied one from this toolchain library.",
        "function_sections": "Enable -ffunction-sections which splits each function into their own subsection allowing link time garbage collection.",
        "data_sections": "Enable -fdata-sections which splits each statically defined block memory into their own subsection allowing link time garbage collection.",
        "gc_sections": "Enable garbage collection at link stage. Only useful if at least function_sections and data_sections is enabled.",
        "use_semihosting": "Link picolibc's semihosting library last, so stdout, stdin, stderr and _exit reach the host through a debugger or an emulator. A program that doesn't use them links none of it. This is only used when the os=baremetal.",
        "skip_static_destructors": "Add -fno-c++-static-destructors so objects with static storage don't register their destructors to run at exit. Bare-metal programs never exit, and the registration links in __cxa_atexit and its table. This is only used when the os=baremetal.",
    }

    def validate(self):
        supported_build_operating_systems = ["Linux", "Macos", "Windows"]
        if not self.settings_build.os in supported_build_operating_systems:
            raise ConanInvalidConfiguration(
                f"The build os '{self.settings_build.os}' is not supported. "
                "Pre-compiled binaries are only available for "
                f"{supported_build_operating_systems}."
            )

        supported_build_architectures = {
            "Linux": ["armv8", "x86_64"],
            "Macos": ["armv8", "x86_64"],
            "Windows": ["armv8", "x86_64"],
        }

        if (
            not self.settings_build.arch
            in supported_build_architectures[str(self.settings_build.os)]
        ):
            build_os = str(self.settings_build.os)
            raise ConanInvalidConfiguration(
                f"The build architecture '{self.settings_build.arch}' "
                f"is not supported for {self.settings_build.os}. "
                "Pre-compiled binaries are only available for "
                f"{supported_build_architectures[build_os]}."
            )

        # Validate version-variant compatibility
        if self.settings_target:
            variant = self._determine_llvm_variant()

            try:
                available_variants = list(
                    self.conan_data['sources'][self.version].keys())
                if variant not in available_variants:
                    target_arch = self.settings_target.get_safe('arch')
                    target_os = self.settings_target.get_safe('os')
                    raise ConanInvalidConfiguration(
                        f"Version {self.version} does not support the '{variant}' variant "
                        f"required for target {target_os}/{target_arch}. "
                        f"Available variants for {self.version}: {available_variants}. "
                        f"Hint: ARM Cortex-M targets require version 20.1.0."
                    )
            except KeyError:
                raise ConanInvalidConfiguration(
                    f"Version {self.version} is not defined in conandata.yml"
                )

    def source(self):
        pass

    def build(self):
        pass

    def _determine_llvm_variant(self):
        """Determine which LLVM variant to download based on target architecture"""
        # The command for cross compiling this project for a particular binary,
        # in order to fetch the binaries for that version of LLVM use:
        #
        #      conan create all -pr:b default -pr:h hal/mcu/stm32f103c8 -pr:h hal/tc/llvm-20.1.0 --version=20.1.0 --build-require
        #
        # This will set the settings_target which will download the appropriate
        # fork of LLVM for that architecture.
        if not self.settings_target:
            self.output.debug("Using upstream LLVM binary")
            return "upstream"

        TARGET_OS = self.settings_target.get_safe("os")
        TARGET_ARCH = self.settings_target.get_safe("arch")

        self.output.debug(
            f"host: os: '{TARGET_OS}', architecture: '{TARGET_ARCH}'")

        # ARM Cortex-M baremetal gets special ARM Embedded Toolchain
        if TARGET_OS == "baremetal" and TARGET_ARCH in [
            "cortex-m0", "cortex-m0plus", "cortex-m1",
            "cortex-m3", "cortex-m4", "cortex-m4f",
            "cortex-m7", "cortex-m7f", "cortex-m7d",
            "cortex-m23", "cortex-m33", "cortex-m33f",
            "cortex-m35p", "cortex-m35pf",
            "cortex-m55", "cortex-m85",
        ]:
            self.output.debug("Using ARM Embedded LLVM fork")
            return "arm-embedded"

        # Everything else uses regular LLVM
        # This includes:
        # - RISC-V (riscv32, riscv64)
        # - AVR (avr)
        # - Other ARM variants (cortex-a, etc.)
        # - Host builds
        self.output.debug("Using upstream LLVM binary")
        return "upstream"

    def _extract_macos_dmg(self, url: str, sha256: str):
        # Download and store  to source folder just for storage
        LOCAL_DMG_FILE = Path(self.source_folder) / "llvm.dmg"
        download(self, url, LOCAL_DMG_FILE)

        # Mount the DMG file system onto the build folder
        subprocess.run(
            ["hdiutil", "attach", str(LOCAL_DMG_FILE), "-mountpoint",
             self.build_folder, "-nobrowse", "-readonly", "-quiet"])

        # Copy contents from LLVM directory to package folder
        PATHS = Path(self.build_folder).glob("LLVM-*")
        for path in PATHS:
            self.output.info(f"📁 COPYING Contents of {path}")
            copy(self, "**", src=path, dst=self.package_folder, keep_path=True)
        # Copy contents from LLVM directory to package folder
        PATHS = Path(self.build_folder).glob("ATfE-*")
        for path in PATHS:
            self.output.info(f"📁 COPYING Contents of {path}")
            copy(self, "**", src=path, dst=self.package_folder, keep_path=True)

        # Detach DMG
        subprocess.run(
            ["hdiutil", "detach", self.build_folder, "-force", "-quiet"])

        # Delete DMG file
        Path(LOCAL_DMG_FILE).unlink()

    def _extract(self, url: str, sha256: str):
        if url.endswith(".dmg"):
            self._extract_macos_dmg(url=url, sha256=sha256)
            return

        # Download and extract the LLVM binary package
        # All platforms use tar.xz archives now
        get(self, url, sha256=sha256, strip_root=True,
            destination=self.package_folder)

    def _download_and_install_clang_scan_deps(self,
                                              build_os: str,
                                              build_arch: str):
        CLANG_SCAN_DEPS_SHA256 = {
            "20": {
                "Linux_armv8": "3e92a5c676ddb28d48ef83a37147d031e8100f93c3f1394dd8fd9e3d868e61fd",
                "Linux_x86_64": "8a2b1d64982e3b73d19e283dc3baf1186a8a74634fa2ef72abeb980534fea3b6",
                "Macos_armv8": "14ad7609b9c89e7efd86337c67b89b2975e932ad183e88a21b4a26b19ae1b30c",
                "Macos_x86_64": "b450c31e94987fc0e3a0c568426f0726fdc0b3f10911ebc25e96984b3cf4f282",
                "Windows_armv8": "bf4cbaff98506e326f312a3da0fc4c345fc77055fd4cf8872de788d19d005430",
                "Windows_x86_64": "371c9e9140e63dacbd4e626a41c421e09e46fd17d3930b0d315072140ef0c6a9",
            }
        }

        LLVM_POLYFILL_URL_BASE = f"https://github.com/libhal/llvm-toolchain/releases/download/llvm-{self.version}-polyfill"
        BUILD = f"{build_os}_{build_arch}"
        URL = f"{LLVM_POLYFILL_URL_BASE}/{BUILD}-clang-scan-deps"

        if build_os == "Windows":
            FINAL_FILE_NAME = "clang-scan-deps.exe"
        else:
            FINAL_FILE_NAME = "clang-scan-deps"

        SCAN_DEPS_FILE_DESTINATION = Path(
            self.package_folder) / "bin" / FINAL_FILE_NAME
        download(self, URL,
                 sha256=CLANG_SCAN_DEPS_SHA256[self.version][BUILD],
                 filename=SCAN_DEPS_FILE_DESTINATION)
        chmod(self, SCAN_DEPS_FILE_DESTINATION, execute=True)

    def _download_and_install_icu70(self):
        # LLVM 23's official Linux ARM64 release links lld against ICU 70,
        # which only Ubuntu 22.04 ships. lld's RUNPATH includes
        # $ORIGIN/../lib, so placing the libraries in lib/ is enough. See
        # scripts/package_icu70_polyfill.sh for how the archive is built.
        URL = ("https://github.com/libhal/llvm-toolchain/releases/download/"
               f"llvm-{self.version}-polyfill/Linux_armv8-icu70.tar.gz")
        get(self, URL,
            sha256="ace78ad9364d69b7db57839dabb50031a5ceee20b08f8e7af5fd0e2b75cd510c",
            destination=self.package_folder)

    def _give_preserve_its_own_segment(self):
        """Keep `.preserve` from corrupting `.bin` and `.hex` files.

        picolibc's linker scripts put `.preserve`, the section for data that
        survives a reset, in the same segment as `.bss`. `.data` is between
        them, so its initial values become part of that segment too, and
        llvm-objcopy writes them to their address in RAM instead of flash. A
        `.bin` file is then hundreds of megabytes long.

        The other scripts load the whole program into RAM, so they don't have
        this problem.
        """
        SCRIPTS = ("picolibc.ld", "picolibcpp.ld", "picolibc_inittls.ld")
        RUNTIMES = Path(self.package_folder) / "lib" / "clang-runtimes"
        paths = [path for name in SCRIPTS for path in RUNTIMES.rglob(name)]
        if not paths:
            raise ConanException(f"No picolibc linker scripts in {RUNTIMES}")

        # replace_in_file() raises an exception if a script doesn't contain
        # the text. If a new version causes that, check whether it still needs
        # this change.
        for path in paths:
            replace_in_file(self, path,
                            "\tram_init PT_LOAD;\n",
                            "\tram_preserve PT_LOAD;\n"
                            "\tram_init PT_LOAD;\n")
            replace_in_file(self, path,
                            "\t\tPROVIDE(__preserve_end__ = .);\n"
                            "\t} >ram AT>ram :ram\n",
                            "\t\tPROVIDE(__preserve_end__ = .);\n"
                            "\t} >ram AT>ram :ram_preserve\n")

    def package(self):
        VARIANT = self._determine_llvm_variant()
        BUILD_OS = str(self.settings_build.os)
        BUILD_ARCH = str(self.settings_build.arch)

        self.output.info(f'VARIANT: {VARIANT}')
        self.output.info(f'BUILD_OS: {BUILD_OS}, BUILD_ARCH: {BUILD_ARCH}')

        URL = self.conan_data["sources"][self.version][VARIANT][BUILD_OS][BUILD_ARCH]["url"]
        SHA256 = self.conan_data["sources"][self.version][VARIANT][BUILD_OS][BUILD_ARCH]["sha256"]

        if VARIANT == "arm-embedded" and self.version == "20":
            # Download & install the missing `clang-scan-deps` from  ARM
            # toolchain (ARM's LLVM fork) does not include the binary. These
            # binaries were taken from the upstream LLVM project and added to
            # this directory.
            self._download_and_install_clang_scan_deps(BUILD_OS, BUILD_ARCH)
        self._extract(URL, SHA256)

        if VARIANT == "arm-embedded":
            self._give_preserve_its_own_segment()

        if (VARIANT == "upstream" and self.version == "23" and
                BUILD_OS == "Linux" and BUILD_ARCH == "armv8"):
            self._download_and_install_icu70()

    def setup_arm_cortex_m(self):
        # Prevent this package's lib/ directory (which holds the
        # arm-embedded LLVM fork's own bundled libc++.dylib) from leaking
        # into DYLD_LIBRARY_PATH/LD_LIBRARY_PATH for the build environment.
        # Without this, host-context tools invoked in the same activated
        # environment (e.g. ninja) can pick up this package's libc++
        # instead of their own, causing symbol-mismatch crashes like
        # "Symbol not found: __ZNSt12length_errorD1Ev". Mirrors the same
        # clear already done in setup_mac_osx() and setup_linux() below -
        # safe here too because this package is package_type="application"
        # consumed via tool_requires, so cpp_info.libdirs isn't used for
        # the actual cross-link step's -L flags (that comes from clang's
        # own bundled resource-dir/sysroot), only for Conan's environment
        # generation.
        self.cpp_info.libdirs = []

        # Configure CMake for cross-compilation
        self.conf_info.define(
            "tools.cmake.cmaketoolchain:system_name", "Generic")
        self.conf_info.define(
            "tools.cmake.cmaketoolchain:system_processor", "ARM")

        # Architecture-specific flags for ARM Cortex-M
        ARCH_MAP = {
            "cortex-m0": {
                "target": "armv6m-none-eabi",
                "cpu": "cortex-m0",
                "float_abi": "soft"
            },
            "cortex-m0plus": {
                "target": "armv6m-none-eabi",
                "cpu": "cortex-m0plus",
                "float_abi": "soft"
            },
            "cortex-m1": {
                "target": "armv6m-none-eabi",
                "cpu": "cortex-m1",
                "float_abi": "soft"
            },
            "cortex-m3": {
                "target": "armv7m-none-eabi",
                "cpu": "cortex-m3",
                "float_abi": "soft"
            },
            "cortex-m4": {
                "target": "armv7em-none-eabi",
                "cpu": "cortex-m4",
                "float_abi": "soft"
            },
            "cortex-m4f": {
                "target": "armv7em-none-eabihf",
                "cpu": "cortex-m4",
                "float_abi": "hard",
                "fpu": "fpv4-sp-d16"
            },
            "cortex-m7": {
                "target": "armv7em-none-eabi",
                "cpu": "cortex-m7",
                "float_abi": "soft"
            },
            "cortex-m7f": {
                "target": "armv7em-none-eabihf",
                "cpu": "cortex-m7",
                "float_abi": "hard",
                "fpu": "fpv5-sp-d16"
            },
            "cortex-m7d": {
                "target": "armv7em-none-eabihf",
                "cpu": "cortex-m7",
                "float_abi": "hard",
                "fpu": "fpv5-d16"
            },
            "cortex-m23": {
                "target": "armv8m.base-none-eabi",
                "cpu": "cortex-m23",
                "float_abi": "soft"
            },
            "cortex-m33": {
                "target": "armv8m.main-none-eabi",
                "cpu": "cortex-m33",
                "float_abi": "soft"
            },
            "cortex-m33f": {
                "target": "armv8m.main-none-eabihf",
                "cpu": "cortex-m33",
                "float_abi": "hard",
                "fpu": "fpv5-sp-d16"
            },
            "cortex-m35pf": {
                "target": "armv8m.main-none-eabihf",
                "cpu": "cortex-m35p",
                "float_abi": "hard",
                "fpu": "fpv5-sp-d16"
            },
            "cortex-m55": {
                "target": "armv8.1m.main-none-eabi",
                "cpu": "cortex-m55",
                "float_abi": "soft"
            },
            "cortex-m85": {
                "target": "armv8.1m.main-none-eabi",
                "cpu": "cortex-m85",
                "float_abi": "soft"
            },
        }

        c_flags = []
        cxx_flags = []
        exelinkflags = []
        definitions = [
            # LLVM's libc++ implementation needs a definition for the threads
            # API. Without this, the libc++ headers will emit a compile time
            # "error" stating that the thread API must be defined.
            "_LIBCPP_HAS_NO_THREADS=1"
        ]

        if self.options.default_linker_script:
            exelinkflags.append("-Wl,--default-script=picolibcpp.ld")

        if (self.options.default_arch and self.settings_target and
                self.settings_target.get_safe('arch') in ARCH_MAP):
            ARCH_CONFIG = ARCH_MAP[self.settings_target.get_safe('arch')]

            # Add target triple
            target_flag = f"-target {ARCH_CONFIG['target']}"
            c_flags.append(target_flag)
            cxx_flags.append(target_flag)
            exelinkflags.append(target_flag)

            # Add CPU specification
            cpu_flag = f"-mcpu={ARCH_CONFIG['cpu']}"
            c_flags.append(cpu_flag)
            cxx_flags.append(cpu_flag)
            exelinkflags.append(cpu_flag)

            # Add float ABI
            float_flag = f"-mfloat-abi={ARCH_CONFIG['float_abi']}"
            c_flags.append(float_flag)
            cxx_flags.append(float_flag)
            exelinkflags.append(float_flag)

            # Add FPU if specified
            if "fpu" in ARCH_CONFIG:
                fpu_flag = f"-mfpu={ARCH_CONFIG['fpu']}"
                c_flags.append(fpu_flag)
                cxx_flags.append(fpu_flag)
                exelinkflags.append(fpu_flag)

        if self.options.use_semihosting:
            # Only the library, not picolibc's semihosting startup code
            # (crt0-semihost), which makes a semihosting call before main()
            # and so stops any program run without a debugger. The linker
            # takes what it needs from the library: stdout and _exit for a
            # program that prints, and nothing for one that doesn't.
            #
            # CMake puts its standard libraries after every other library, so
            # a library that defines its own stdout wins over this one. The
            # exe link flags come before them and would lose that.
            self.conf_info.update("tools.cmake.cmaketoolchain:extra_variables", {
                "CMAKE_C_STANDARD_LIBRARIES": "-lsemihost",
                "CMAKE_CXX_STANDARD_LIBRARIES": "-lsemihost",
            })

        if self.options.skip_static_destructors:
            cxx_flags.append("-fno-c++-static-destructors")

        self.output.info(f'c_flags: {c_flags}')
        self.output.info(f'cxx_flags: {cxx_flags}')
        self.output.info(f'exelinkflags: {exelinkflags}')

        self.conf_info.append("tools.build:cflags", c_flags)
        self.conf_info.append("tools.build:cxxflags", cxx_flags)
        self.conf_info.append("tools.build:exelinkflags", exelinkflags)
        self.conf_info.append("tools.build:defines", definitions)

        self._set_std_modules_json(cxx_flags)

    def _set_std_modules_json(self, cxx_flags):
        """Point CMake's `import std` support at the target's libc++ module.

        CMake 4.5 finds the std module with
        `clang++ -print-file-name=libc++.modules.json`, without the target
        flags from CMAKE_CXX_FLAGS. For a Cortex-M target that returns the
        host's file (e.g. macOS's /usr/lib/libc++.modules.json), which can't
        build for the target. Ask clang with the target flags, so it picks the
        multilib's own file, and hand that to CMake with
        CMAKE_CXX_STDLIB_MODULES_JSON. Older CMake ignores the variable.
        """
        if not cxx_flags:
            return

        bin_dir = Path(self.package_folder) / "bin"
        # "clang++.exe" on Windows hosts
        clang = next((path for path in (bin_dir / "clang++",
                                        bin_dir / "clang++.exe")
                      if path.exists()), None)
        if clang is None:
            self.output.warning(
                f"No clang++ in {bin_dir}, so `import std` won't work")
            return

        # Each flag can hold its value after a space, like "-target <triple>"
        args = [arg for flag in cxx_flags for arg in flag.split()]
        try:
            result = subprocess.run(
                [str(clang), *args, "-print-file-name=libc++.modules.json"],
                capture_output=True, text=True, check=True)
        except (OSError, subprocess.CalledProcessError) as error:
            self.output.warning(
                f"Could not find libc++.modules.json for the target: {error}")
            return

        modules_json = Path(result.stdout.strip())
        # clang prints the bare name when it can't find the file
        if not modules_json.is_absolute() or not modules_json.exists():
            self.output.warning(
                "This LLVM has no libc++.modules.json for the target, so "
                "`import std` won't work")
            return

        # clang prints "<prefix>/bin/../lib/...", so drop the "bin/.."
        modules_json = modules_json.resolve()
        self.output.info(f"libc++.modules.json: {modules_json}")
        self.conf_info.update("tools.cmake.cmaketoolchain:extra_variables", {
            "CMAKE_CXX_STDLIB_MODULES_JSON": modules_json.as_posix(),
        })

    @property
    def _lib_path(self) -> Path:
        return Path(self.package_folder) / "lib"

    @property
    def _linker(self) -> str:
        # Use Apple's ld when targeting macOS instead of ld64.lld. The macOS
        # SDK's .tbd stubs are versioned alongside Apple's ld, and lld lags
        # behind them: e.g. the macOS 27 SDK lists an `arm64e.x1`
        # architecture that ld64.lld from LLVM 20 and 22 rejects as "unknown
        # architecture", so nothing links. Apple's ld always understands the
        # SDK it ships with, and clang's Darwin driver hands it this
        # package's libLTO.dylib via -lto_library, so LTO still works.
        if (self.settings_target and
                self.settings_target.get_safe("os") == "Macos"):
            return "ld"
        return "lld"

    def add_common_flags(self):
        c_flags = []
        cxx_flags = []
        exelinkflags = [f"-fuse-ld={self._linker} "]

        if self.options.lto:
            c_flags.append("-flto ")
            cxx_flags.append("-flto ")
            exelinkflags.append("-flto ")

        if self.options.function_sections:
            c_flags.append("-ffunction-sections ")
            cxx_flags.append("-ffunction-sections ")

        if self.options.data_sections:
            c_flags.append("-fdata-sections ")
            cxx_flags.append("-fdata-sections ")

        if self.options.gc_sections:
            if self.settings_target:
                if self.settings_target.get_safe("os") == "Macos":
                    exelinkflags.append("-Wl,-dead_strip ")
                elif self.settings_target.get_safe("os") != "Windows":
                    exelinkflags.append("-Wl,--gc-sections ")
                else:
                    pass
                    # LLVM will apply gc-sections automatically for Windows

        if (self.options.lto and
            self.options.keep_lto_object and
            self.settings_target):
            if self.settings_target.get_safe("os") == "Macos":
                # Apple's ld64 (and lld's Mach-O driver) merges LTO input
                # into a temp object file that gets deleted after linking,
                # which breaks `dsymutil` on the
                # final binary. Pointing -object_path_lto at a directory
                # (instead of a fixed filename) makes the linker generate a
                # unique name per link, so multiple executables built from
                # the same build tree don't clobber each other's object.
                # "." is used rather than an absolute path so this works
                # under any build system (CMake, Meson, Autotools, ...):
                # they all invoke the linker with cwd set to the build
                # directory, which always exists.
                exelinkflags.append("-Wl,-object_path_lto,./ ")

        self.conf_info.append("tools.build:cflags", c_flags)
        self.conf_info.append("tools.build:cxxflags", cxx_flags)
        self.conf_info.append("tools.build:exelinkflags", exelinkflags)

    def setup_linux(self):
        self.cpp_info.libdirs = []

        library_path = ""
        if self.settings.arch == "x86_64":
            library_path = self._lib_path / "x86_64-unknown-linux-gnu"
        elif self.settings.arch == "armv8":
            library_path = self._lib_path / "aarch64-unknown-linux-gnu"

        EXELINKFLAGS = [
            f"-Wl,-rpath,{str(library_path)} "
            f"-L{str(library_path)} ",
            "-lc++ "
            "-lc++abi "
        ]

        for flag in EXELINKFLAGS:
            self.conf_info.append("tools.build:exelinkflags", flag)

    def setup_windows(self):
        # This may look a bit odd but the gnu:disable_flag instructs Conan
        # to ignore the host profile's libcxx settings with regards to the
        # generated conan_toolchain.cmake file.
        #
        # If this is removed, then building with this the `-std=libc++` flag
        # will result in a warning from the compiler about the argument being
        # unused.
        self.conf_info.append("tools.gnu:disable_flags", 'libcxx')

    def setup_mac_osx(self):
        # Disable Conan's automatic library directories
        self.cpp_info.libdirs = []

        # Statically link this package's own libc++/libc++abi for LLVM 22+.
        #
        # Upstream libc++ headers assume the libc++ library they run against
        # is the same version. Apple's system libc++ lags behind upstream
        # releases, and upstream headers lack Apple's availability markup, so
        # LLVM 22/23 programs reference symbols the system dylib may not have
        # (e.g. std::__hash_memory on macOS 14/15, the vtable for
        # std::__bad_variant_access_with_msg on macOS 26).
        #
        # Linking the bundled libc++ dynamically instead caused two copies of
        # libc++ in one process whenever ASan is used (its runtime links the
        # system libc++), and a libc++abi abort on macOS 26. Static linking
        # gives every program the libc++ that matches its headers, with no
        # dependency on the system libc++ version. It also exposes libc++ to
        # link-time analysis. LLVM 20/21 headers work with the system libc++,
        # so they keep using it.
        #
        # -no_exported_symbols keeps the executable's libc++ private. Without
        # it, dyld coalesces the executable's weak libc++ symbols with those
        # of any system libc++ loaded into the process (the ASan runtime
        # loads one), which mixes the two copies again (bad-free in
        # std::locale::~locale at exit).
        if int(str(self.version).split(".")[0]) >= 22:
            self.conf_info.append("tools.build:exelinkflags", "-nostdlib++ ")
            self.conf_info.append("tools.build:exelinkflags",
                                  "-Wl,-no_exported_symbols ")
            self.conf_info.append("tools.build:exelinkflags",
                                  f"{self._lib_path / 'libc++.a'} ")
            self.conf_info.append("tools.build:exelinkflags",
                                  f"{self._lib_path / 'libc++abi.a'} ")

    def package_info(self):
        self.conf_info.define("tools.build:compiler_executables", {
            "c": "clang",
            "cpp": "clang++",
            "asm": "clang",
            "ar": "llvm-ar",
            "ld": self._linker,
            "nm": "llvm-nm",
            "objcopy": "llvm-objcopy",
            "objdump": "llvm-objdump",
            "ranlib": "llvm-ranlib",
            "strip": "llvm-strip",
        })

        # Add CMake compiler and utility tools
        cmake_extra_variables = {
            "CMAKE_C_COMPILER": "clang",
            "CMAKE_CXX_COMPILER": "clang++",
            "CMAKE_ASM_COMPILER": "clang",
            "CMAKE_LINKER": self._linker,
            "CMAKE_AR": "llvm-ar",
            "CMAKE_NM": "llvm-nm",
            "CMAKE_OBJCOPY": "llvm-objcopy",
            "CMAKE_OBJDUMP": "llvm-objdump",
            "CMAKE_RANLIB": "llvm-ranlib",
            "CMAKE_STRIP": "llvm-strip",
            "CMAKE_SIZE_UTIL": "llvm-size",
            "CMAKE_ADDR2LINE": "llvm-addr2line",
            "CMAKE_EXPERIMENTAL_EXPORT_PACKAGE_DEPENDENCIES": "1942b4fa-b2c5-4546-9385-83f254070067",
        }

        self.conf_info.update(
            "tools.cmake.cmaketoolchain:extra_variables", cmake_extra_variables)

        self.buildenv_info.define("LLVM_INSTALL_DIR", self.package_folder)
        self.buildenv_info.define("CC", "clang")
        self.buildenv_info.define("CXX", "clang++")
        self.buildenv_info.define("AS", "clang")
        self.buildenv_info.define("AR", "llvm-ar")
        self.buildenv_info.define("LD", self._linker)
        self.buildenv_info.define("NM", "llvm-nm")
        self.buildenv_info.define("OBJCOPY", "llvm-objcopy")
        self.buildenv_info.define("OBJDUMP", "llvm-objdump")
        self.buildenv_info.define("RANLIB", "llvm-ranlib")
        self.buildenv_info.define("SIZE", "llvm-size")
        self.buildenv_info.define("STRINGS", "llvm-strings")
        self.buildenv_info.define("STRIP", "llvm-strip")
        self.buildenv_info.define("ADDR2LINE", "llvm-addr2line")
        self.buildenv_info.define("GDB", "lldb")

        # Determine which OS we're targeting
        target_os = None
        target_arch = None
        if self.settings_target:
            target_os = self.settings_target.get_safe('os')
            target_arch = self.settings_target.get_safe('arch')
        else:
            # Native build - target is same as host
            target_os = str(self.settings.os)
            target_arch = str(self.settings.arch)

        if target_os:
            self.add_common_flags()
            if target_os == 'Macos':
                self.setup_mac_osx()
            elif target_os == 'Linux':
                self.setup_linux()
            elif target_os == 'Windows':
                self.setup_windows()
            elif target_os == 'baremetal':
                if target_arch and target_arch.startswith('cortex-m'):
                    self.setup_arm_cortex_m()

    def package_id(self):
        # All options should be removed as none of them should impact the
        # package id hash. These options are only used for delivering command
        # line arguments via the package_info.
        self.info.options.clear()

        # Clear all settings - only the variant matters
        self.info.settings.clear()

        # Only keep the variant in the package_id
        variant = self._determine_llvm_variant()
        self.info.conf.define("user.llvm:variant", variant)
