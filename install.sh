#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
umask 077
export PYTHONDONTWRITEBYTECODE=1

die() { printf 'nv410m: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
sh install.sh [--with-module | --check [--with-module] | --status | --uninstall]
Из GitHub: sh -c "$installer" nv410m-install OWNER [те же опции]
По умолчанию: установить игровые профили в домашний каталог.
--with-module: также собрать и сохранить nv410m.ko для текущего ядра.
--check: только проверить PCI и готовность; --status: показать установленные файлы.
--uninstall: удалить пользовательский пакет. До удаления можно выполнить nv410m restore.
EOF
}

need() {
    command -v "$1" >/dev/null 2>&1 || die "нет команды $1 (пакет $2)."
}

owner=
if [ "$0" = nv410m-install ]; then
    owner=${1:-}
    case $owner in
        ''|*[!a-zA-Z0-9-]*|-*|*-) die 'после nv410m-install укажите GitHub OWNER.' ;;
    esac
    shift
fi

action=install
with_module=no
for option do
    case $option in
        --with-module) with_module=yes ;;
        --check|--status|--uninstall)
            [ "$action" = install ] || die 'укажите только одно действие.'
            action=${option#--}
            ;;
        -h|--help) usage; exit 0 ;;
        *) die "неизвестный параметр: $option. См. --help." ;;
    esac
done
case "$action:$with_module" in
    status:yes|uninstall:yes) die '--with-module нужен только для установки или --check.' ;;
esac
[ "$(id -u)" -ne 0 ] || die 'запустите от обычного пользователя без sudo.'

case ${HOME:-} in
    /*) ;;
    *) die 'нужен абсолютный путь в HOME.' ;;
esac
data=$HOME/.local/share/nv410m-linux
bin=$HOME/.local/bin
launcher=$bin/nv410m
entry=$data/current/nv410m
module=target/gf119/nv410m.ko
work=
release=
lock=
new_launcher=no

exists() { [ -e "$1" ] || [ -L "$1" ]; }
our_launcher() { [ -L "$launcher" ] && [ "$(readlink -- "$launcher")" = "$entry" ]; }

managed_release() {
    [ -d "$1" ] && [ ! -L "$1" ] && [ -f "$1/.nv410m-release" ]
}

current_release() {
    current=
    if exists "$data/current"; then
        [ -L "$data/current" ] || die "чужой путь: $data/current."
        current=$(readlink -- "$data/current")
        case $current in
            release.*/*|release.) die "неверная ссылка: $data/current." ;;
            release.*) ;;
            *) die "неверная ссылка: $data/current." ;;
        esac
        managed_release "$data/$current" || die "не найдена управляемая версия: $data/$current."
    fi
}

cleanup() {
    if [ -n "$release" ] && [ "$(readlink -- "$data/current" 2>/dev/null || :)" != "${release##*/}" ]; then
        if [ "$new_launcher" = yes ] && our_launcher; then rm -f -- "$launcher"; fi
        rm -rf -- "$release"
    fi
    if [ -n "$work" ]; then rm -rf -- "$work"; fi
    if [ -n "$lock" ]; then rmdir -- "$lock" 2>/dev/null || :; fi
    if [ "$action" = uninstall ] && [ -n "$lock" ]; then rmdir -- "$data" 2>/dev/null || :; fi
}
trap cleanup 0
trap 'exit 1' HUP INT TERM

lock_installation() {
    [ ! -L "$data" ] || die "каталог установки не должен быть ссылкой: $data."
    mkdir -p -- "$data"
    mkdir -- "$data/.lock" 2>/dev/null || die "занят $data/.lock; проверьте, не выполняется ли другая установка."
    lock=$data/.lock
    current_release
}

status() {
    [ ! -L "$data" ] || die "каталог установки не должен быть ссылкой: $data."
    current_release
    if [ -z "$current" ]; then
        printf '%s\n' 'Профили nv410m-linux не установлены.'
        return
    fi
    printf 'Профили: %s\n' "$data/$current"
    if our_launcher; then
        printf 'Команда: %s\n' "$launcher"
    else
        printf 'Ссылка команды отсутствует; запуск: %s\n' "$entry"
    fi
    if [ -f "$data/$current/$module" ]; then
        printf 'Локальный файл модуля: %s\n' "$data/$current/$module"
        printf 'Ядро сборки: %s. Установщик модуль не загружает.\n' "$(cat "$data/$current/.kernel-release")"
    else
        printf '%s\n' 'Модуль не установлен; профили используют работающий Nouveau.'
    fi
}

uninstall() {
    if ! exists "$data"; then status; return; fi
    lock_installation
    if our_launcher; then rm -- "$launcher"; fi
    if [ -n "$current" ]; then rm -- "$data/current"; fi
    for version in "$data"/release.*; do
        if managed_release "$version"; then rm -rf -- "$version"; fi
    done
    printf '%s\n' 'Управляемые файлы удалены. Настройки игр и резервная копия Sober сохранены.'
}

case $action in
    status) status; exit ;;
    uninstall) uninstall; exit ;;
esac

need python3 python3
if [ "$with_module" = yes ]; then
    need make build-essential
    need cc build-essential
    need patch patch
    need objcopy binutils
    need nm binutils
    if ! [ -x /sbin/modinfo ]; then need modinfo kmod; fi
fi

if [ -n "$owner" ]; then
    need curl curl
    work=$(mktemp -d)
    curl -fsSL "https://codeload.github.com/$owner/nv410m-linux/tar.gz/refs/heads/main" \
        -o "$work/source.tar.gz" --proto '=https' --proto-redir '=https'
    mkdir -- "$work/source"
    tar -xzf "$work/source.tar.gz" -C "$work/source" --strip-components=1
    source=$work/source
else
    source=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
fi
[ -f "$source/gf119/preflight.py" ] || die 'запустите install.sh из полного дерева исходников.'

set -- --require-410m
if [ "$with_module" = yes ]; then set -- "$@" --require-build; fi
if ! command -v glxinfo >/dev/null 2>&1; then
    printf '%s\n' 'Для проверки и запуска игр потребуется glxinfo (mesa-utils) в графической сессии.'
fi
python3 "$source/gf119/preflight.py" "$@" || die 'предпроверка не пройдена.'
if [ "$action" = check ]; then exit 0; fi

lock_installation
mkdir -p -- "$bin"
if exists "$launcher" && ! our_launcher; then die "не перезаписываю $launcher."; fi
release=$(mktemp -d "$data/release.XXXXXXXX")
touch "$release/.nv410m-release"
mkdir -- "$release/gf119" "$release/tools"
cp -- "$source"/gf119/games.py "$source"/gf119/preflight.py "$source"/gf119/check_module.py \
    "$source"/gf119/README.md "$release/gf119/"
cp -- "$source/tools/gpu_binding.py" "$release/tools/"
cp -R -- "$source/README.md" "$source/LICENSE" "$source/COPYING" "$source/LICENSES" \
    "$source/install.sh" "$source/nv410m" "$release/"
chmod u+x -- "$release/nv410m"

if [ "$with_module" = yes ]; then
    if [ -z "$work" ]; then work=$(mktemp -d); fi
    build=$work/build
    mkdir -p -- "$build/target/gf119"
    cp -R -- "$source/gf119" "$build/"
    cp -R -- "$source/target/gf119/upstream" "$build/target/gf119/"
    krel=$(uname -r)
    make -C "$build/gf119" -j1 KREL="$krel" KDIR="/lib/modules/$krel/build"
    mkdir -p -- "$release/target/gf119"
    cp -- "$build/$module" "$release/$module"
    printf '%s\n' "$krel" >"$release/.kernel-release"
fi

ln -s -- "${release##*/}" "$release/.next"
if ! our_launcher; then
    ln -s -- "$entry" "$launcher"
    new_launcher=yes
fi
mv -Tf -- "$release/.next" "$data/current"
status
