#!/bin/zsh
# Builds the two DMGs for a release: one for Apple silicon, one for Intel Macs.
# Signs and notarizes them when GRABBIT_SIGN_IDENTITY is set (see scripts/notarize.sh).
# Doesn't publish anything. Upload the DMGs to a GitHub Release yourself when you're ready.
set -euo pipefail
cd "${0:A:h}/.."
version=$(<VERSION)
# An open browser finds out from this whether it still runs the extension from before the update.
extension=$(sed -n 's/.*"version": "\([0-9.]*\)".*/\1/p' extension/manifest.json)
[[ $extension == $version ]] || { echo "extension/manifest.json says $extension, but this is $version."; exit 1; }
# What the window after the update shows. Something meant for a later version would never be seen.
for new in $(sed -n 's/.*News(version: "\([0-9.]*\)".*/\1/p' Sources/News.swift); do
    if [[ $(printf '%s\n' $new $version | sort -V | tail -1) != $version ]]; then
        echo "Sources/News.swift has something new in $new, but this is $version."; exit 1
    fi
    [[ $new == $version ]] && news=1
done
echo "▸ Grabbit $version $([[ -n ${news:-} ]] && echo "shows what is new after the update" || echo "has nothing in Sources/News.swift, so the update only gets a notification")"
scripts/newer-tools.py || (( $? == 2 )) || echo "▸ Take them in with scripts/newer-tools.py --update, unless you know why not"
# A Grabbit that updates itself takes only what is signed with the same certificate as before.
if [[ -z ${GRABBIT_CERTIFICATE:-} ]]; then
    echo "Set GRABBIT_CERTIFICATE to the folder from scripts/certificate.sh. Without it, nobody can update to this."; exit 1
fi
for arch in arm64 x86_64; do
    scripts/build-app.sh --arch $arch --dmg
    codesign --verify -R="identifier \"no.wiltrus.grabbit\" and certificate leaf = H\"$(<scripts/certificate.txt)\"" build/Grabbit.app \
        || { echo "This isn't signed with the certificate in scripts/certificate.txt."; exit 1; }
    [[ $(codesign -dv build/Grabbit.app 2>&1) == *"(runtime)"* ]] || { echo "Other programs can load their code into this one."; exit 1; }
done
if [[ -n ${GRABBIT_SIGN_IDENTITY:-} ]]; then
    for dmg in build/Grabbit-$version-*.dmg; do scripts/notarize.sh "$dmg"; done
fi
# Every Mac fetches this once a week, so its number of downloads is the number of Macs. See Sources/Count.swift.
echo "A Mac with Grabbit $version fetches this file once a week, to show how many use it. It can be turned off in Settings." \
    > build/Grabbit-$version.count
cd build && shasum -a 256 Grabbit-$version-*.dmg | tee Grabbit-$version.sha256
echo "▸ Upload the DMGs, Grabbit-$version.sha256 and Grabbit-$version.count"
