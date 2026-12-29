#!/bin/zsh
# Makes the certificate Grabbit is signed with, once: scripts/certificate.sh <folder outside this repo>
#
# It costs nothing, and Apple doesn't know it, so the first opening is as before. But every version signed with it is the
# same app to macOS, which then remembers what Grabbit is allowed to do. And a Grabbit that updates itself takes nothing
# that is signed with another one. So never make a new one, and keep the folder safe: with it, anyone can make an update that
# Grabbit trusts. Without it, everyone has to download the next version by hand.
set -euo pipefail
folder=${1:?Usage: scripts/certificate.sh <folder outside this repo>}
[[ -e $folder/grabbit.keychain ]] && { echo "There is one in $folder already."; exit 1; }
umask 077
mkdir -p "$folder/Library/Preferences"; folder=${folder:A}; cd "$folder"
password=$(/usr/bin/openssl rand -hex 24)
print -r -- "$password" > password
print -l '[req]' 'distinguished_name=name' 'x509_extensions=use' 'prompt=no' '[name]' 'CN=Grabbit' '[use]' \
    'keyUsage=critical,digitalSignature' 'extendedKeyUsage=critical,codeSigning' 'basicConstraints=critical,CA:false' > request
/usr/bin/openssl req -x509 -newkey rsa:3072 -nodes -days 10950 -config request -keyout key.pem -out certificate.pem 2>/dev/null
/usr/bin/openssl pkcs12 -export -inkey key.pem -in certificate.pem -out key.p12 -passout file:password -name Grabbit
# A home of its own, so your own keychains aren't touched.
export HOME=$folder
security create-keychain -p "$password" "$folder/grabbit.keychain"
security set-keychain-settings "$folder/grabbit.keychain"
security import key.p12 -k "$folder/grabbit.keychain" -P "$password" -T /usr/bin/codesign >/dev/null
security set-key-partition-list -S apple-tool:,apple: -s -k "$password" "$folder/grabbit.keychain" >/dev/null
security list-keychains -d user -s "$folder/grabbit.keychain"
rm key.pem request
echo "▸ Made in $folder. Its fingerprint goes in scripts/certificate.txt:"
/usr/bin/openssl x509 -in certificate.pem -noout -fingerprint -sha1 | sed 's/.*=//; s/://g'
