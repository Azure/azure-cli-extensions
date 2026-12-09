# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Embedded Linux bash script for NVMe readiness checks.

The script is sent to VMs via Azure RunCommand and executes remotely.
It never runs locally. See _linux_checks.py for the Python wrapper.
"""


def get_linux_check_script():
    """Return the Linux NVMe readiness check bash script.

    This script is sent to the VM via RunCommand. It checks:
    - azure-vm-utils presence (recommended for NVMe symlinks and io_timeout)
    - NVMe driver in initrd/initramfs (or built into kernel)
    - nvme_core.io_timeout grub parameter
    - /etc/fstab for deprecated device names (/dev/sd*, /dev/disk/azure/scsi*)

    Supports: Ubuntu, Debian, RHEL, CentOS, Rocky, AlmaLinux, SLES, OL, Azure Linux, Mariner
    Flags: -fix (apply fixes), -dryrun (stage changes in /tmp/nvme-conversion-dryrun/)
    """
    return _LINUX_SCRIPT


_LINUX_SCRIPT = r"""#!/bin/bash

# Set default values
fix=false
dry_run=false
distro=""
nvme_vm_utils_ready=false
nvme_fallback_ready=false

# Staging directory for dry-run mode
staging_dir=""

setup_dryrun() {
    staging_dir="/tmp/nvme-conversion-dryrun"
    rm -rf "$staging_dir" || return 1
    mkdir -p "$staging_dir/original" "$staging_dir/modified" "$staging_dir/diffs" || return 1
    echo "$(hostname)" > "$staging_dir/hostname"
    echo "$distro" > "$staging_dir/distro"
    uname -r > "$staging_dir/kernel"
    echo "[INFO] Dry-run mode: staging changes in $staging_dir"
}

# Function to display usage
usage() {
    echo "Usage: $0 [-fix] [-dryrun]"
    exit 1
}

# Parse command line arguments
while [ $# -gt 0 ]; do
    case "$1" in
        -fix)
            fix=true
            ;;
        -dryrun)
            dry_run=true
            fix=true
            ;;
        *)
            usage
            ;;
    esac
    shift
done

# Determine the Linux distribution
if [ -f /etc/os-release ]; then
    source /etc/os-release
    distro="$ID"
elif [ -f /etc/debian_version ]; then
    distro="debian"
elif [ -f /etc/SuSE-release ]; then
    distro="suse"
elif [ -f /etc/redhat-release ]; then
    distro="redhat"
elif [ -f /etc/centos-release ]; then
    distro="centos"
elif [ -f /etc/rocky-release ]; then
    distro="rocky"
else
    echo "[ERROR] Unsupported distribution."
    exit 1
fi
echo "[INFO] Operating system detected: $distro"

# Setup dry-run staging if enabled
if $dry_run && $fix; then
    setup_dryrun || exit 1
fi

nvme_boot_file_exists() {
    local image="$1"
    image="${image#\"}"; image="${image%\"}"
    image="${image#\'}"; image="${image%\'}"
    case "$image" in
        *'$'*|"") return 1 ;;
        \(*\)/*) image="/${image#*)/}" ;;
    esac
    [ -f "$image" ] && return 0
    case "$image" in
        /boot/*) return 1 ;;
        *) [ -f "/boot/${image#/}" ] ;;
    esac
}

nvme_tuned_initrd() {
    local env_file
    for env_file in /boot/grub2/grubenv /boot/grub/grubenv; do
        [ -f "$env_file" ] || continue
        if [ ! -r "$env_file" ]; then
            echo "[ERROR] Cannot read GRUB environment: $env_file" >&2
            return 1
        fi
        awk '/^tuned_initrd=/ { sub(/^tuned_initrd=/, ""); print; exit }' "$env_file"
        return
    done
}

# Module packages can populate an older /lib/modules directory without
# installing that kernel. Package file lists also retain missing boot images.
collect_guest_kernels() {
    local image_files packages status package files config field image rest kernel existing duplicate
    local reference expanded boot_file initrd_verified
    local references=() expanded_files=()
    case "$distro" in
        ubuntu|debian)
            if ! packages=$(dpkg-query -W -f '${db:Status-Status} ${binary:Package}\n' 'linux-image-*' 2>&1); then
                echo "[ERROR] Cannot query installed guest kernel packages: $packages" >&2
                return 1
            fi
            image_files=""
            while read -r status package; do
                [ "$status" = installed ] || continue
                if ! files=$(dpkg-query -L "$package" 2>&1); then
                    echo "[ERROR] Cannot query guest kernel files for $package: $files" >&2
                    return 1
                fi
                image_files+=$'\n'"$files"
            done <<< "$packages"
            ;;
        *)
            if ! image_files=$(rpm -qa --qf '[%{FILENAMES}\n]' 'kernel*' 2>&1); then
                echo "[ERROR] Cannot query installed guest kernel files: $image_files" >&2
                return 1
            fi
            ;;
    esac
    for image in /boot/vmlinuz-* /boot/vmlinux-* /boot/Image-* \
                 /lib/modules/*/vmlinuz /usr/lib/modules/*/vmlinuz \
                 /lib/modules/*/Image /usr/lib/modules/*/Image; do
        [ -f "$image" ] && image_files+=$'\n'"$image"
    done
    for config in /boot/grub/grub.cfg /boot/grub2/grub.cfg /etc/grub2-efi.cfg /boot/loader/entries/*.conf; do
        [ -f "$config" ] || continue
        if [ ! -r "$config" ]; then
            echo "[ERROR] Cannot read guest boot configuration: $config" >&2
            return 1
        fi
        while read -r field image rest || [ -n "$field" ]; do
            case "$field" in
                linux|linuxefi|linux16)
                    if ! nvme_boot_file_exists "$image"; then
                        echo "[ERROR] Missing boot file referenced by $config: $image" >&2
                        return 1
                    fi
                    image_files+=$'\n'"/boot/${image##*/}"
                    ;;
                initrd|initrdefi|initrd16)
                    initrd_verified=false
                    read -r -a references <<< "$image $rest"
                    for reference in "${references[@]}"; do
                        expanded="$reference"
                        case "$reference" in
                            '$tuned_initrd'|'${tuned_initrd}')
                                expanded=$(nvme_tuned_initrd) || return 1
                                ;;
                        esac
                        read -r -a expanded_files <<< "$expanded"
                        for boot_file in "${expanded_files[@]}"; do
                            if ! nvme_boot_file_exists "$boot_file"; then
                                echo "[ERROR] Missing boot file referenced by $config: $boot_file" >&2
                                return 1
                            fi
                            initrd_verified=true
                        done
                    done
                    if ! $initrd_verified; then
                        echo "[ERROR] No resolvable initrd file in $config." >&2
                        return 1
                    fi
                    ;;
            esac
        done < "$config"
    done
    guest_kernels=()
    while IFS= read -r image; do
        image="${image#\"}"
        image="${image%\"}"
        image="${image#\'}"
        image="${image%\'}"
        case "$image" in
            /lib/modules/*/vmlinuz|/usr/lib/modules/*/vmlinuz|/lib/modules/*/Image|/usr/lib/modules/*/Image)
                kernel="${image%/*}"
                kernel="${kernel##*/}"
                ;;
            /boot/vmlinuz-*|/boot/vmlinux-*|/vmlinuz-*|/vmlinux-*|/boot/Image-*|/Image-*)
                kernel="${image##*/}"
                kernel="${kernel#*-}"
                ;;
            *) continue ;;
        esac
        case "$image" in
            */vmlinux-*.gz|*/vmlinux-*.xz|*/vmlinux-*.zst|*/Image-*.gz|*/Image-*.xz|*/Image-*.zst)
                kernel="${kernel%.*}"
                ;;
        esac
        case "$kernel" in
            ""|0-rescue-*) continue ;;
        esac
        if [[ ! "$kernel" =~ ^[a-zA-Z0-9_.+~-]+$ ]]; then
            echo "[ERROR] Invalid guest kernel release in boot image path: $image" >&2
            return 1
        fi
        if [ ! -d "/lib/modules/$kernel" ]; then
            echo "[ERROR] No guest module directory found for kernel $kernel." >&2
            return 1
        fi
        duplicate=false
        for existing in "${guest_kernels[@]}"; do
            [ "$existing" = "$kernel" ] && duplicate=true && break
        done
        $duplicate || guest_kernels+=("$kernel")
    done <<< "$image_files"
    if [ "${#guest_kernels[@]}" -eq 0 ]; then
        echo "[ERROR] No installed or boot-referenced guest kernels found." >&2
        return 1
    fi
}

# Function to check if azure-vm-utils is installed
check_azure_vm_utils() {
    echo "[INFO] Checking for azure-vm-utils..."
    nvme_vm_utils_ready=false
    nvme_fallback_ready=false
    if command -v azure-nvme-id &>/dev/null; then
        echo "[INFO] azure-vm-utils is installed (azure-nvme-id found)."
        if [ -f /etc/udev/rules.d/80-azure-disk.rules ] || [ -f /lib/udev/rules.d/80-azure-disk.rules ] || [ -f /usr/lib/udev/rules.d/80-azure-disk.rules ]; then
            nvme_vm_utils_ready=true
            echo "[INFO] 80-azure-disk.rules is present. NVMe disk symlinks and io_timeout will be managed by udev."
        else
            echo "[WARNING] azure-nvme-id found but 80-azure-disk.rules is missing. Udev symlinks may not work after conversion."
        fi
    else
        echo "[WARNING] azure-vm-utils is not installed."
        echo "[WARNING] After conversion, /dev/disk/azure/ symlinks for NVMe disks may not be available."
        echo "[WARNING] Install azure-vm-utils from https://github.com/Azure/azure-vm-utils for best NVMe experience."
    fi
    if [ -f /etc/udev/rules.d/99-azure-nvme-fallback.rules ] || { ! $nvme_vm_utils_ready && $fix; }; then
        _install_fallback_udev_rules || return 1
        nvme_fallback_ready=true
    elif ! $nvme_vm_utils_ready; then
        echo "[WARNING] Use --fix-os to install fallback rules, or migrate alias-dependent mounts to UUIDs."
    fi
}

# Fallback udev rule for NVMe disks when azure-vm-utils is not available.
# Provides: io_timeout=240s, /dev/disk/azure/root, /dev/disk/azure/data/by-lun/N
# Does NOT provide: by-name, by-serial, by-index (those require azure-nvme-id binary)
# Existing extension-managed rules are reconciled even when azure-vm-utils is installed.
_FALLBACK_UDEV_RULE='# Fallback Azure NVMe udev rules (installed by az nvme-conversion)
# Keep this file current while workloads depend on its legacy root aliases.
ACTION!="add|change", GOTO="azure_nvme_fallback_end"
SUBSYSTEM!="block", GOTO="azure_nvme_fallback_end"
KERNEL!="nvme*", GOTO="azure_nvme_fallback_end"
ENV{ID_MODEL}!="MSFT NVMe Accelerator v1.0", GOTO="azure_nvme_fallback_end"

# Set io_timeout to 240 seconds for remote NVMe disks
ENV{DEVTYPE}=="disk", ATTRS{nsid}=="?*", ATTR{queue/io_timeout}="240000"

# OS disk: namespace ID 1
KERNEL=="nvme*[0-9]n*[0-9]", ENV{DEVTYPE}=="disk", ATTRS{nsid}=="1", SYMLINK+="disk/azure/root"
KERNEL=="nvme*[0-9]n*[0-9]p[0-9]*", ENV{DEVTYPE}=="partition", ATTRS{nsid}=="1", SYMLINK+="disk/azure/root-part%n"

# Data disks: namespace ID 2+ maps to LUN = nsid - 2
KERNEL=="nvme*[0-9]n*[0-9]", ENV{DEVTYPE}=="disk", ATTRS{nsid}=="?*", ATTRS{nsid}!="1", PROGRAM="/bin/sh -ec '\''echo $$((%s{nsid}-2))'\''", SYMLINK+="disk/azure/data/by-lun/%c"
KERNEL=="nvme*[0-9]n*[0-9]p[0-9]*", ENV{DEVTYPE}=="partition", ATTRS{nsid}=="?*", ATTRS{nsid}!="1", PROGRAM="/bin/sh -ec '\''echo $$((%s{nsid}-2))'\''", SYMLINK+="disk/azure/data/by-lun/%c-part%n"

LABEL="azure_nvme_fallback_end"'

_install_fallback_udev_rules() {
    local _target="/etc/udev/rules.d/99-azure-nvme-fallback.rules"

    if [ -f "$_target" ]; then
        local _existing _expected
        _existing=$(awk 'NF && $0 !~ /^[[:space:]]*#/' "$_target") || return 1
        _expected=$(printf '%s\n' "$_FALLBACK_UDEV_RULE" | awk 'NF && $0 !~ /^[[:space:]]*#/') || return 1
        if [ "$_existing" = "$_expected" ]; then
            echo "[INFO] Fallback udev rule already installed at $_target"
            return
        fi
        if ! $fix; then
            echo "[ERROR] Extension-managed fallback udev rules are outdated. Use --fix-os to repair them."
            return 1
        fi
    fi

    if $dry_run; then
        echo "[DRYRUN] Would install fallback udev rule at $_target"
        echo "$_FALLBACK_UDEV_RULE" > "$staging_dir/modified/99-azure-nvme-fallback.rules" || return 1
        return
    fi

    echo "[INFO] Installing fallback NVMe udev rule at $_target"
    mkdir -p /etc/udev/rules.d || return 1
    echo "$_FALLBACK_UDEV_RULE" > "$_target" || return 1
    if ! udevadm control --reload-rules 2>/dev/null; then
        echo "[WARNING] Cannot reload udev rules now; the installed rules will apply at the next boot."
    fi
    echo "[INFO] Fallback udev rule installed. Provides:"
    echo "[INFO]   - io_timeout=240s for NVMe remote disks"
    echo "[INFO]   - /dev/disk/azure/root symlink"
    echo "[INFO]   - /dev/disk/azure/data/by-lun/N symlinks"
    echo "[INFO]   Note: by-name/by-serial/by-index require azure-vm-utils"
}

# Function to check if NVMe driver is in initrd/initramfs or built into the kernel
nvme_module_builtin() {
    grep -Eq "(^|/)($2)[.]ko$" "/lib/modules/$1/modules.builtin" 2>/dev/null
}

nvme_verify_boot_images() {
    local tool="$1" nvme_builtin="$2" pci_builtin="$3" image listing missing=false
    shift 3
    for image in "$@"; do
        if ! listing=$("$tool" "$image" 2>&1); then
            echo "[ERROR] Cannot inspect boot image $image."
            return 2
        fi
        if ! $nvme_builtin && ! grep -Eq '(^|[/[:space:]])nvme[.]ko([.](xz|gz|zst))?([[:space:]]|$)' <<< "$listing"; then
            echo "[WARNING] NVMe PCI driver missing in $image."
            missing=true
        fi
        if ! $pci_builtin && ! grep -Eq '(^|[/[:space:]])(hv_pci|pci[-_]hyperv)[.]ko([.](xz|gz|zst))?([[:space:]]|$)' <<< "$listing"; then
            echo "[WARNING] Hyper-V PCI driver missing in $image."
            missing=true
        fi
    done
    ! $missing
}

check_nvme_driver() {
    local kernel="${1:-$(uname -r)}" nvme_builtin=false pci_builtin=false tool image status module
    local candidates=() images=()
    echo "[INFO] Checking NVMe and Hyper-V PCI boot drivers for $kernel..."
    local kernel_image found_kernel=false
    for kernel_image in "/boot/vmlinuz-$kernel" "/boot/vmlinux-$kernel" \
                        "/boot/vmlinux-$kernel.gz" "/boot/vmlinux-$kernel.xz" "/boot/vmlinux-$kernel.zst" \
                        "/boot/Image-$kernel" "/boot/Image-$kernel.gz" "/boot/Image-$kernel.xz" "/boot/Image-$kernel.zst" \
                        "/lib/modules/$kernel/vmlinuz" "/usr/lib/modules/$kernel/vmlinuz" \
                        "/lib/modules/$kernel/Image" "/usr/lib/modules/$kernel/Image"; do
        [ -f "$kernel_image" ] && found_kernel=true && break
    done
    if ! $found_kernel; then
        echo "[ERROR] No usable kernel image found for kernel $kernel."
        return 1
    fi
    nvme_module_builtin "$kernel" nvme && nvme_builtin=true
    nvme_module_builtin "$kernel" 'hv_pci|pci[-_]hyperv' && pci_builtin=true
    if $nvme_builtin && $pci_builtin; then
        echo "[INFO] NVMe and Hyper-V PCI drivers are built into kernel $kernel."
        return 0
    fi
    case "$distro" in
        ubuntu|debian)
            tool=lsinitramfs
            candidates=("/boot/initrd.img-$kernel")
            ;;
        suse|sles)
            tool=lsinitrd
            candidates=("/boot/initrd-$kernel" "/boot/initramfs-$kernel.img")
            ;;
        redhat|rhel|centos|rocky|almalinux|azurelinux|mariner|ol)
            tool=lsinitrd
            candidates=("/boot/initramfs-$kernel.img")
            ;;
        *)
            echo "[ERROR] Unsupported distribution for NVMe driver preparation."
            return 1
            ;;
    esac
    for image in "${candidates[@]}"; do
        [ -f "$image" ] && images+=("$image")
    done
    if [ "${#images[@]}" -eq 0 ]; then
        echo "[ERROR] No usable boot image found for kernel $kernel."
        return 1
    fi
    if nvme_verify_boot_images "$tool" "$nvme_builtin" "$pci_builtin" "${images[@]}"; then
        echo "[INFO] Required boot drivers verified for $kernel."
        return 0
    else
        status=$?
        [ "$status" -eq 1 ] || return 1
    fi
    if ! $fix; then
        echo "[ERROR] Required boot drivers are missing for $kernel."
        return 1
    fi
    if $dry_run; then
        echo "[DRYRUN] Would explicitly include NVMe/Hyper-V PCI drivers and rebuild $kernel."
        if [ "$tool" = lsinitramfs ]; then
            printf '%s\n' 'nvme' 'pci-hyperv' > "$staging_dir/modified/initramfs-modules.txt" || return 1
            printf '%s\n' 'update-initramfs -u -k all' >> "$staging_dir/modified/initramfs-commands.txt" || return 1
        else
            printf '%s\n' 'add_drivers+=" nvme nvme-core pci-hyperv "' > "$staging_dir/modified/dracut-nvme.conf" || return 1
            printf '%s\n' 'dracut -f --regenerate-all' >> "$staging_dir/modified/initramfs-commands.txt" || return 1
        fi
        return 0
    fi
    case "$distro" in
        ubuntu|debian)
            mkdir -p /etc/initramfs-tools || return 1
            touch /etc/initramfs-tools/modules || return 1
            for module in nvme pci-hyperv; do
                if ! grep -qxF "$module" /etc/initramfs-tools/modules; then
                    printf '%s\n' "$module" >> /etc/initramfs-tools/modules || return 1
                fi
            done
            update-initramfs -u -k all || return 1
            ;;
        *)
            mkdir -p /etc/dracut.conf.d || return 1
            printf '%s\n' 'add_drivers+=" nvme nvme-core pci-hyperv "' > /etc/dracut.conf.d/nvme.conf || return 1
            dracut -f --regenerate-all || return 1
            ;;
    esac
    if ! nvme_verify_boot_images "$tool" "$nvme_builtin" "$pci_builtin" "${images[@]}"; then
        echo "[ERROR] Required boot drivers remain unavailable after rebuilding $kernel."
        return 1
    fi
    echo "[INFO] Required boot drivers repaired and verified for $kernel."
}

# Function to check nvme_core.io_timeout parameter
nvme_timeout_entries_ready() {
    awk -v format="${2:-grub}" '
        format == "grubby" && /^index=/ { entries++ }
        (format == "grub" && /^[[:space:]]*linux(efi|16)?[[:space:]]+/) ||
        (format == "bls" && /^[[:space:]]*options([[:space:]]|$)/) ||
        (format == "grubby" && /^args=/) {
            seen++
            line = $0
            if (line ~ /^[[:space:]]*args=/) {
                sub(/^[[:space:]]*args="/, "", line)
                sub(/"$/, "", line)
            }
            fields = split(line, args, /[[:space:]]+/)
            count = 0
            for (i = 1; i <= fields; i++) {
                if (args[i] ~ /^nvme_core[.]io_timeout=/) {
                    count++
                    if (args[i] != "nvme_core.io_timeout=240") bad = 1
                }
            }
            if (count != 1) bad = 1
        }
        END { exit !(seen && !bad && (format != "grubby" || entries == seen)) }
    ' "${1:--}"
}

nvme_timeout_ready() {
    if [ "$2" != true ]; then
        nvme_timeout_entries_ready "$1"
        return
    fi
    if grep -Eq '^[[:space:]]*linux(efi|16)?[[:space:]]+' "$1" 2>/dev/null; then
        nvme_timeout_entries_ready "$1" || return 1
    fi
    if command -v grubby &>/dev/null; then
        local entries
        if ! entries=$(grubby --info=ALL); then
            echo "[ERROR] Cannot inspect effective BLS kernel arguments."
            return 1
        fi
        nvme_timeout_entries_ready - grubby <<< "$entries"
    else
        local entry found=false
        for entry in /boot/loader/entries/*.conf; do
            [ -f "$entry" ] || continue
            found=true
            nvme_timeout_entries_ready "$entry" bls || return 1
        done
        if ! $found; then
            echo "[ERROR] No BLS kernel entries found."
            return 1
        fi
    fi
}

set_nvme_timeout_defaults() {
    if [ ! -f "$1" ]; then
        echo "[ERROR] Grub defaults not found: $1."
        return 1
    fi
    local key
    for key in GRUB_CMDLINE_LINUX GRUB_CMDLINE_LINUX_DEFAULT; do
        if grep -Eq "^[[:space:]]*$key=" "$1" && ! grep -Eq "^[[:space:]]*$key=[\"']" "$1"; then
            echo "[ERROR] Expected quoted $key in $1."
            return 1
        fi
    done
    if ! sed -i -E "/^[[:space:]]*GRUB_CMDLINE_LINUX(_DEFAULT)?=[\"']/ { s/(^|[[:space:]\"'])nvme_core[.]io_timeout=[^[:space:]\"']+/\1/g; }" "$1"; then
        echo "[ERROR] Failed to update timeout defaults in $1."
        return 1
    fi
    if grep -Eq '^[[:space:]]*GRUB_CMDLINE_LINUX=' "$1"; then
        sed -i -E "s/^([[:space:]]*GRUB_CMDLINE_LINUX=[\"'])/\1nvme_core.io_timeout=240 /" "$1" || return 1
    else
        printf '\nGRUB_CMDLINE_LINUX="nvme_core.io_timeout=240"\n' >> "$1" || return 1
    fi
}

check_nvme_timeout() {
    echo "[INFO] Checking nvme_core.io_timeout parameter..."

    local _rhel7_efi_config=""
    case "$distro" in
        redhat|rhel|centos)
            if [ -r /etc/os-release ] &&
               ( . /etc/os-release; [ "${VERSION_ID%%.*}" = 7 ] ) &&
               { [ -e /etc/grub2-efi.cfg ] || [ -L /etc/grub2-efi.cfg ]; }; then
                if ! _rhel7_efi_config=$(readlink -e /etc/grub2-efi.cfg); then
                    echo "[ERROR] Cannot resolve guest EFI configuration /etc/grub2-efi.cfg."
                    return 1
                fi
                case "$_rhel7_efi_config" in
                    /boot/efi/EFI/*/grub.cfg) ;;
                    *) echo "[ERROR] Unsupported guest EFI configuration: $_rhel7_efi_config"; return 1 ;;
                esac
                # Older RHEL EFI uses a full config, not the modern redirect stub.
                if ! grep -Eq '^[[:space:]]*linux(efi|16)?[[:space:]]+' "$_rhel7_efi_config"; then
                    echo "[ERROR] Expected standalone kernel entries in $_rhel7_efi_config; refusing to overwrite."
                    return 1
                fi
            fi
            ;;
    esac

    local _grub_config _bls=false
    if [ -n "$_rhel7_efi_config" ]; then
        _grub_config="$_rhel7_efi_config"
    elif [[ "$distro" = ubuntu || "$distro" = debian ]] && [ -f /boot/grub/grub.cfg ]; then
        _grub_config=/boot/grub/grub.cfg
    elif [ -f /boot/grub2/grub.cfg ]; then
        _grub_config=/boot/grub2/grub.cfg
    elif [ -f /boot/grub/grub.cfg ]; then
        _grub_config=/boot/grub/grub.cfg
    else
        case "$distro" in
            ubuntu|debian) _grub_config=/boot/grub/grub.cfg ;;
            *) _grub_config=/boot/grub2/grub.cfg ;;
        esac
    fi
    if [ -z "$_rhel7_efi_config" ] &&
       { grep -Eq "^[[:space:]]*GRUB_ENABLE_BLSCFG=[\"']?true[\"']?([[:space:]]|$)" /etc/default/grub 2>/dev/null ||
         grep -Eq '^[[:space:]]*blscfg([[:space:]]|$)' "$_grub_config" 2>/dev/null; }; then
        _bls=true
    fi

    if nvme_timeout_ready "$_grub_config" "$_bls"; then
        echo "[INFO] nvme_core.io_timeout is set to 240."
        if $dry_run && $fix; then
            echo "[DRYRUN] nvme_core.io_timeout already set to 240. No grub changes needed."
            echo "nvme_core_io_timeout=240" > "$staging_dir/modified/nvme-timeout-status.txt"
            echo "status=already_configured" >> "$staging_dir/modified/nvme-timeout-status.txt"
        fi
    else
        echo "[WARNING] nvme_core.io_timeout is not set to 240."
        if $fix; then
            if $_bls && ! command -v grubby &>/dev/null; then
                echo "[ERROR] grubby is required to repair BLS kernel entries."
                return 1
            fi
            if $dry_run; then
                echo "[DRYRUN] Staging grub changes..."
                cp /etc/default/grub "$staging_dir/original/grub" || return 1
                cp /etc/default/grub "$staging_dir/modified/grub" || return 1
                set_nvme_timeout_defaults "$staging_dir/modified/grub" || return 1
                diff -u "$staging_dir/original/grub" "$staging_dir/modified/grub" > "$staging_dir/diffs/grub.diff" 2>&1 || [ "$?" -eq 1 ] || return 1
                echo "[DRYRUN] Grub diff staged in $staging_dir/diffs/grub.diff"
                cat "$staging_dir/diffs/grub.diff"
                echo "[DRYRUN] Would regenerate $_grub_config"
                if $_bls; then
                    echo "[DRYRUN] Would run: grubby --update-kernel=ALL --remove-args=nvme_core.io_timeout --args=nvme_core.io_timeout=240"
                    echo "bls_enabled=true" >> "$staging_dir/modified/nvme-timeout-status.txt"
                    echo "grubby_available=true" >> "$staging_dir/modified/nvme-timeout-status.txt"
                fi
            else
                echo "[INFO] Setting nvme_core.io_timeout to 240..."
                set_nvme_timeout_defaults /etc/default/grub || return 1
                case "$distro" in
                    ubuntu|debian)
                        GRUB_DISABLE_OS_PROBER=true update-grub || return 1
                        ;;
                    redhat|rhel|centos|rocky|almalinux|suse|sles|opensuse*|ol|azurelinux|mariner)
                        if ! GRUB_DISABLE_OS_PROBER=true grub2-mkconfig -o "$_grub_config"; then
                            echo "[ERROR] Failed to regenerate $_grub_config."
                            return 1
                        fi
                        ;;
                    *)
                        echo "[ERROR] Unsupported distribution for nvme_core.io_timeout fix."
                        return 1
                        ;;
                esac
                if $_bls; then
                    grubby --update-kernel=ALL --remove-args="nvme_core.io_timeout" --args="nvme_core.io_timeout=240" || return 1
                    echo "[INFO] Updated BLS entries via grubby."
                fi
                if nvme_timeout_ready "$_grub_config" "$_bls"; then
                    echo "[INFO] nvme_core.io_timeout set successfully."
                else
                    echo "[ERROR] Failed to set nvme_core.io_timeout."
                    return 1
                fi
            fi
        else
            echo "[ERROR] nvme_core.io_timeout is not set to 240."
            return 1
        fi
    fi
}

# Function to check /etc/fstab for deprecated device names
nvme_device_uuid() {
    command blkid -s UUID -o value "$1"
}

nvme_fstab_device_needs_uuid() {
    local device="$1"
    if [[ "$device" =~ ^/dev/sd[a-z]+[0-9]*$ || "$device" =~ ^/dev/disk/azure/scsi[0-9]+/lun[0-9]+(-part[0-9]+)?$ ]]; then
        return 0
    elif [[ "$device" =~ ^/dev/disk/azure/root(-part[0-9]+)?$ ]]; then
        ! $nvme_fallback_ready
    elif [[ "$device" =~ ^/dev/disk/azure/data/by-lun/[0-9]+(-part[0-9]+)?$ ]]; then
        ! $nvme_vm_utils_ready && ! $nvme_fallback_ready
    elif [[ "$device" =~ ^/dev/disk/azure/os(-part[0-9]+)?$ || "$device" =~ ^/dev/disk/azure/data/by-(name|serial|index)/.+$ ]]; then
        ! $nvme_vm_utils_ready
    else
        return 1
    fi
}

nvme_fstab_has_devices() {
    local line device rest
    [ -r "$1" ] || return 2
    while IFS= read -r line || [ -n "$line" ]; do
        read -r device rest <<< "$line"
        if nvme_fstab_device_needs_uuid "$device"; then
            return 0
        fi
    done < "$1"
    return 1
}

nvme_migrate_fstab() {
    local line device rest uuid missing=false
    : > "$2" || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        read -r device rest <<< "$line"
        if nvme_fstab_device_needs_uuid "$device"; then
            if uuid=$(nvme_device_uuid "$device") && [[ -n "$uuid" && "$uuid" != *[[:space:]]* ]]; then
                line="${line/"$device"/UUID=$uuid}"
                echo "[INFO] Resolved $device to UUID=$uuid."
            else
                echo "[ERROR] Cannot resolve UUID for $device; leaving the original fstab unchanged."
                missing=true
            fi
        fi
        printf '%s\n' "$line" >> "$2" || return 1
    done < "$1"
    ! $missing
}

check_fstab() {
    echo "[INFO] Checking /etc/fstab for deprecated device names..."
    if [ ! -r /etc/fstab ]; then
        echo "[ERROR] Cannot read /etc/fstab."
        return 1
    fi
    if nvme_fstab_has_devices /etc/fstab; then
        :
    else
        if [ "$?" -ne 1 ]; then
            echo "[ERROR] Cannot inspect /etc/fstab."
            return 1
        fi
        echo "[INFO] /etc/fstab has no deprecated device names."
        return 0
    fi
    if ! $fix; then
        echo "[ERROR] /etc/fstab contains device names or Azure aliases without a verified NVMe provider."
        return 1
    fi
    if $dry_run; then
        cp /etc/fstab "$staging_dir/original/fstab" || return 1
        nvme_migrate_fstab /etc/fstab "$staging_dir/modified/fstab" || return 1
        diff -u "$staging_dir/original/fstab" "$staging_dir/modified/fstab" > "$staging_dir/diffs/fstab.diff" 2>&1 || [ "$?" -eq 1 ] || return 1
        cat "$staging_dir/diffs/fstab.diff" || return 1
        return 0
    fi
    cp /etc/fstab /etc/fstab.bak || return 1
    rm -f /etc/fstab.new || return 1
    nvme_migrate_fstab /etc/fstab /etc/fstab.new || return 1
    mv /etc/fstab.new /etc/fstab || return 1
    if nvme_fstab_has_devices /etc/fstab; then
        echo "[ERROR] Deprecated device names remain in /etc/fstab."
        return 1
    fi
    echo "[INFO] /etc/fstab updated with UUIDs; original saved as /etc/fstab.bak."
}

# Run the checks
failed=false
if ! collect_guest_kernels; then
    echo "NVME_PREPARATION_RESULT:FAILED"
    exit 1
fi
check_azure_vm_utils || failed=true
for kernel in "${guest_kernels[@]}"; do
    check_nvme_driver "$kernel" || failed=true
done
check_nvme_timeout || failed=true
check_fstab || failed=true
if $failed; then echo "NVME_PREPARATION_RESULT:FAILED"; exit 1; fi

# Generate dry-run summary report
if $dry_run && $fix; then
    echo ""
    echo "[DRYRUN] ============================================"
    echo "[DRYRUN] Summary report for $(hostname)"
    echo "[DRYRUN] Distro: $distro | Kernel: $(uname -r)"
    echo "[DRYRUN] Staging directory: $staging_dir"
    echo "[DRYRUN] ============================================"
    echo "[DRYRUN] Files in staging directory:"
    find "$staging_dir" -type f | sort | while read -r f; do
        echo "[DRYRUN]   $f"
    done
    echo "[DRYRUN] ============================================"
    echo "[DRYRUN] No system files were modified."
fi

if $dry_run; then echo "NVME_PREPARATION_RESULT:DRYRUN"; else echo "NVME_PREPARATION_RESULT:READY"; fi
exit 0
"""
