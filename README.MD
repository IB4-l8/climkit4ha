# Climkit Integration für Home Assistant

Eine HACS-kompatible Integration für Climkit. Ermöglicht das Auslesen von globalen Liegenschaftsdaten sowie das selektive Hinzufügen einzelner Teilnehmer (Zähler) direkt über die Home Assistant Benutzeroberfläche.

## Features
- **GUI-Konfiguration:** Sicheres Einrichten via Login und Site-ID.
- **Teilnehmer-Filter:** Wähle beim Setup flexibel aus, welche Mieter/Zähler importiert werden sollen.
- **Auto-Typisierung:** Erkennt automatisch Strom- (kWh), Wasser- ($m^3$) oder Wärmezähler und ordnet die passenden Home Assistant Geräteklassen zu.

## Installation via HACS

1. Gehe in Home Assistant auf **HACS** -> **Integrationen**.
2. Klicke oben rechts auf die drei Punkte und wähle **Benutzerdefinierte Repositories** (*Custom repositories*).
3. Füge die URL deines GitHub-Repositories hinzu und wähle als Kategorie **Integration**.
4. Klicke auf **Hinzufügen** und installiere die "Climkit" Integration.
5. Starte Home Assistant neu.

## Konfiguration
Nach dem Neustart findest du die Integration unter **Einstellungen** -> **Geräte & Dienste** -> **Integration hinzufügen**. Suche dort nach "Climkit".