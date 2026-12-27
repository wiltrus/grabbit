#!/bin/zsh
# Makes the short films in assets/news, for the window that tells what is new after an update (Sources/News.swift).
# Each folder in scripts/news draws one, with what they share in scripts/news/Film.swift. Needs ffmpeg. Give a name to make only that one.
#
#   scripts/news.sh [name]
set -euo pipefail
setopt extended_glob
cd "${0:A:h}/.."
RATE=50 SCALE=2 WIDTH=960 HEIGHT=540
mkdir -p assets/news build/obj
for folder in scripts/news/${1:-*}(/); do
    name=${folder:t}
    draw=build/obj/news-$name
    newer=(Sources/*.swift(Nom[1]) scripts/news/Film.swift "$folder/main.swift")
    if [[ ! -x $draw || $newer[1] -nt $draw || $newer[2] -nt $draw || $newer[3] -nt $draw ]]; then
        swiftc -O -target "$(uname -m)-apple-macos13" Sources/^main.swift(.) scripts/news/Film.swift "$folder/main.swift" -o "$draw"
    fi
    # H.264, which every Mac with macOS 13 plays without effort. Without setparams nobody writes down that these are sRGB
    # colours, and macOS shows them too light.
    "$draw" $RATE $SCALE | ffmpeg -nostdin -v error -y -f rawvideo -pix_fmt bgra -s ${WIDTH}x$HEIGHT -r $RATE -i pipe:0 \
        -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=iec61966-2-1:colorspace=bt709" \
        -an -c:v libx264 -preset slow -tune animation -crf 17 -movflags +faststart "assets/news/$name.mp4"
    ls -l "assets/news/$name.mp4"
done
