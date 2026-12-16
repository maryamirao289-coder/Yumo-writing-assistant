$ErrorActionPreference="Stop"
Set-Location "$PSScriptRoot\.."
$env:Path="$env:JAVA_HOME\bin;$env:Path"
$bt="$env:ANDROID_HOME\build-tools\36.0.0"
$jar="$env:ANDROID_HOME\platforms\android-35\android.jar"
$out="build\apk"
function Confirm-Step {if($LASTEXITCODE){throw "构建失败 $LASTEXITCODE"}}
New-Item -ItemType Directory -Force "$out\res\drawable","$out\assets","$out\classes","release" | Out-Null
Copy-Item icon.png "$out\res\drawable\icon.png" -Force
& npm.cmd run build
Confirm-Step
& python -c "from contest import TEMPLATES; import json;open('build/templates.json','w').write(json.dumps(TEMPLATES))"
Confirm-Step
& .\node_modules\.bin\esbuild.cmd android/mobile.js --bundle --minify --outfile=build/mobile.js
Confirm-Step
$html=(Get-Content -Raw web/index.html).Replace("/*theme*/",(Get-Content -Raw web/style.css)).Replace("/*bundle*/",((Get-Content -Raw web/app.js)+";"+(Get-Content -Raw build/mobile.js)).Replace("</script>","<\/script>"))
[IO.File]::WriteAllText("$pwd\$out\assets\index.html",$html)
& javac -source 8 -target 8 -encoding UTF-8 -classpath $jar -d "$out\classes" android/Writer.java
Confirm-Step
& "$bt\d8.bat" --lib $jar --min-api 26 --output $out (Get-ChildItem -Recurse "$out\classes" -Filter *.class).FullName
Confirm-Step
& "$bt\aapt.exe" package -f -M android/AndroidManifest.xml -S "$out\res" -A "$out\assets" -I $jar -F "$out\raw.apk"
Confirm-Step
Push-Location $out
try {& "$bt\aapt.exe" add raw.apk classes.dex;Confirm-Step}finally{Pop-Location}
& "$bt\zipalign.exe" -f -p 4 "$out\raw.apk" "$out\aligned.apk"
Confirm-Step
$apk="release\Yumo-2.0.1-Android.apk"
if(!$env:YUMO_KEYSTORE -or !$env:YUMO_PASSWORD){throw "Set YUMO_KEYSTORE and YUMO_PASSWORD"}
& "$bt\apksigner.bat" sign --ks $env:YUMO_KEYSTORE --ks-pass env:YUMO_PASSWORD --out $apk "$out\aligned.apk"
Confirm-Step
& "$bt\apksigner.bat" verify --verbose --print-certs $apk
Confirm-Step
