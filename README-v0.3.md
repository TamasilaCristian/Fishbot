# Verzum Live Vision v0.3.0
Test experimental pentru Windows. Fără injectoare, acces la memoria jocului, drivere sau modificări ale clientului. Verificați regulile serverului înainte de automatizare.

1. Porniți jocul în modul Windowed, aprox. 1482×792, pregătiți undița și momeala. Nu porniți manual pescuitul înainte de START în modul automat.
2. Selectați fereastra Verzum în listă. Mod Automat: o confirmare explicită, apoi aduceți jocul în prim-plan. Trimite SPACE pentru pornire dacă arcul lipsește; dacă arcul și promptul sunt deja vizibile, urmărește indicatorul fără o apăsare de pornire suplimentară.
3. Urmărește indicatorul pe arc și estimează o intersecție cu zona mică; dacă nu o distinge, folosește zona mare. Trimite cel mult o apăsare pentru finalizare. Dacă pierde focusul în timpul rundei sau nu poate detecta corect, se oprește la timeout, fără spam.
4. F8 oprește din orice fereastră. Modul Simulare nu trimite taste.
5. După oprire aplicația creează automat ZIP în Documents/FishBot_Data. Apăsați Deschide folderul raportului, apoi atașați ZIP în conversația ChatGPT. Raportul include events.csv, detections.csv, sessions.csv, summary.json, session_info.json și opțional imagini doar din zona analizată. Nu înregistrează audio și nu încarcă fișiere singură.
6. Repetarea este opțională; nu gestionează automat momeala/inventarul.

## Verificare offline
Pe înregistrarea furnizată de 22,4 s (1488×796), procesată la 30 fps: trei apariții detectate (aprox. 6,13 s, 11,53 s, 17,57 s). În runda a treia a fost găsită o oportunitate în zona mică la aprox. 18,80 s, înaintea mesajului Perfect. Celelalte două secvențe s-au terminat manual înainte de detectarea unei oportunități în zona mică; rezultatele afișate au fost în majoritate clasificate ca Success, Fail, Perfect. Replay-ul nu poate confirma acceptarea tastelor în joc sau rata reală de succes. Valorile de încredere și rezultatele sunt estimări. Geometria a fost măsurată pe filmare — alte scări UI pot necesita recalibrare. Aplicația nu conține material video al utilizatorului.
