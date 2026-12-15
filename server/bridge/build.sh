#!/bin/sh
set -eu

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
build_dir=${1:-"$source_dir/../../.build/server-bridge"}
mkdir -p "$build_dir"
build_dir=$(CDPATH= cd -- "$build_dir" && pwd)
dependencies=$(mktemp -d "$build_dir/spigot.XXXXXXXX")
trap 'rm -rf "$dependencies"' EXIT HUP INT TERM
artifact=spigot-api-1.20.1-R0.1-20230921.163938-66-shaded.jar
url=https://hub.spigotmc.org/nexus/content/repositories/snapshots/org/spigotmc/spigot-api/1.20.1-R0.1-SNAPSHOT
curl --fail --silent --show-error --location "$url/$artifact" -o "$dependencies/$artifact"
(
  cd "$dependencies"
  printf '%s  %s\n' '465c8fce2efa60da5517c312dcc57c957908c608f23f92b14216caecc0e85713' "$artifact" | shasum -a 256 -c -
)
mkdir "$dependencies/classes"
javac --release 17 --add-modules jdk.httpserver -cp "$dependencies/$artifact" \
  -d "$dependencies/classes" "$source_dir/BridgePlugin.java"
jar --create --file "$build_dir/BuildEverythingBridge.jar" \
  -C "$dependencies/classes" . -C "$source_dir" plugin.yml
if [ "${2:-}" = "--check" ]; then
  mkdir "$dependencies/tests"
  classpath="$build_dir/BuildEverythingBridge.jar:$dependencies/$artifact"
  javac --release 17 -cp "$classpath" -d "$dependencies/tests" "$source_dir/tests/PreflightTest.java"
  java -cp "$dependencies/tests:$classpath" PreflightTest
fi
printf '%s\n' "$build_dir/BuildEverythingBridge.jar"
