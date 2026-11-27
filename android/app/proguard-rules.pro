# OkHttp, Media3 ve ZXing kendi kurallarını getirir.
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**
# Vosk, yerel kütüphaneye JNA ile bağlanır: sınıf ve alan adları korunmalı.
-keep class com.sun.jna.** { *; }
-keep class * implements com.sun.jna.** { *; }
-keep class org.vosk.** { *; }
-dontwarn java.awt.**
