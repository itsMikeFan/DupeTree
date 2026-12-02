"""Romanian UI strings (English is the source language and the default)."""

RO = {
    # plurals
    "{n} copy": "{n} copie", "{n} copies": "{n} copii",
    "{n} file": "{n} fișier", "{n} files": "{n} fișiere",
    "{n} group": "{n} grup", "{n} groups": "{n} grupuri",
    "{n} identical group": "{n} grup identic", "{n} identical groups": "{n} grupuri identice",
    "{n} unconfirmed group": "{n} grup neconfirmat", "{n} unconfirmed groups": "{n} grupuri neconfirmate",
    "{n} location": "{n} locație", "{n} locations": "{n} locații",
    # app
    "administrator": "administrator",
    "Done in {s} s: {n} files scanned.": "Gata în {s} s: {n} fișiere scanate.",
    "Fast MFT read on {drives}.": "Citire rapidă MFT pe {drives}.",
    "{n} could not be read.": "{n} nu au putut fi citite.",
    "{n} cloud-only files skipped.": "{n} fișiere doar-în-cloud ignorate.",
    "The scan stopped with an error: {msg}": "Scanarea s-a oprit cu o eroare: {msg}",
    "Scan stopped.": "Scanare oprită.",
    "Could not restart as administrator.": "Nu am putut reporni ca administrator.",
    "Comparing file contents…": "Compar conținutul fișierelor…",
    "Verified: {a} identical, {b} different. {c} files left the basket.":
        "Verificat: {a} identice, {b} diferite. {c} fișiere au ieșit din coș.",
    "Moving files to the Recycle Bin…": "Mut fișierele în Recycle Bin…",
    "Nothing was moved: {msg}": "Nu s-a mutat nimic: {msg}",
    "Moved {files} to the Recycle Bin, freed {size}.": "Am mutat {files} în Recycle Bin, am eliberat {size}.",
    "{n} could not be moved (open in another app or no permission) and stay in the basket.":
        "{n} nu au putut fi mutate (deschise în altă aplicație sau fără permisiuni) și rămân în coș.",
    "Undo": "Anulează",
    "Please wait for the current task to finish.": "Așteaptă să se termine operația curentă.",
    "Restored {files}.": "Am restaurat {files}.",
    "{n} are no longer in the Recycle Bin.": "{n} nu mai sunt în Recycle Bin.",
    "{n} could not be restored.": "{n} nu au putut fi restaurate.",
    "There are no results to export.": "Nu există rezultate de exportat.",
    "Export results": "Exportă rezultatele",
    "Could not save the file: {msg}": "Nu am putut salva fișierul: {msg}",
    "Exported {n} to {path}": "Am exportat {n} în {path}",
    "on {drive}": "pe {drive}",
    # navigation
    "Scan": "Scanare", "Results": "Rezultate", "Cleanup": "Curățare", "History": "Istoric", "Settings": "Setări",
    "selected": "selectat", "Close": "Închide",
    # history
    "Files": "Fișiere", "Size": "Mărime", "Status": "Stare", "Restore selected": "Restaurează selectate",
    "Locations": "Locații", "Groups": "Grupuri", "Reclaimable": "Recuperabil", "Open results": "Deschide rezultatele",
    "No cleanups yet. Files you move to the Recycle Bin appear here so you can restore them.":
        "Nicio curățare încă. Fișierele mutate în Recycle Bin apar aici ca să le poți restaura.",
    "Restore files moved by DupeTree, as long as they are still in the Recycle Bin.":
        "Restaurează fișierele mutate de DupeTree, cât timp sunt încă în Recycle Bin.",
    "Cleanups": "Curățări", "Recent scans": "Scanări recente", "{n} restorable": "{n} de restaurat",
    "Restored": "Restaurat", "In Recycle Bin": "În Recycle Bin", "Not moved": "Nemutat",
    "Select a cleanup or files that are still in the Recycle Bin.":
        "Selectează o curățare sau fișiere care sunt încă în Recycle Bin.",
    # home
    "Removable drive": "Disc amovibil", "Local drive": "Disc local", "{used} of {total} used": "{used} din {total} ocupat",
    "fast": "rapid", "normal": "normal", "Remove": "Elimină", "Find duplicates": "Găsește duplicate",
    "Pick where to look, choose how to search, and scan. Nothing is deleted without your review.":
        "Alege unde să caute și cum, apoi scanează. Nimic nu se șterge fără să verifici tu.",
    "Add folder": "Adaugă folder", "Skipping folders named: {list}": "Sar peste folderele: {list}",
    "Fast NTFS scan reads the drive index directly and needs administrator rights.":
        "Scanarea rapidă NTFS citește direct indexul discului și cere drepturi de administrator.",
    "Restart as administrator": "Repornește ca administrator", "Scan without it": "Scanează fără ea",
    "How to search": "Cum caută", "Last scan: {when}, {size} found": "Ultima scanare: {when}, {size} găsiți",
    "Start scan": "Pornește scanarea", "Choose a folder to scan": "Alege un folder de scanat",
    "Match by content only (any file name)": "Doar după conținut (orice nume)",
    "Ignore copy suffixes (\" - Copy\", \"(1)\", \"Copy of\")": "Ignoră sufixe de copiere („ - Copy”, „(1)”, „Copy of”)",
    "Confirm content by hash (slower, but certain)": "Verifică și conținutul prin hash (mai lent, dar sigur)",
    "Fast NTFS scan (reads the drive index, needs administrator)":
        "Scanare rapidă NTFS (citește direct MFT, cere administrator)",
    "Folder names, separated by commas": "Nume de foldere, separate prin virgulă",
    "Custom options": "Opțiuni personalizate", "Size tolerance": "Toleranță mărime",
    "Minimum file size": "Mărime minimă", "Skip folders named": "Ignoră foldere",
    "No location selected": "Nicio locație selectată", "files over {size}": "fișiere peste {size}",
    "fast NTFS scan": "scanare rapidă NTFS",
    "Quick": "Rapid", "Thorough": "Complet", "Custom": "Personalizat",
    "Same name and size, confirmed by hash. Ignores \" - Copy\", \"(1)\" and \"Copy of\". Best first scan.":
        "Același nume și mărime, confirmat prin hash. Ignoră „ - Copy”, „(1)” și „Copy of”. Cel mai bun pentru prima scanare.",
    "Identical content under any name. Groups by exact size, then hashes. Slower on big drives.":
        "Conținut identic sub orice nume. Grupează după mărime exactă, apoi compară prin hash. Mai lent pe discuri mari.",
    "Choose size tolerance, minimum size, hashing and fast NTFS scan yourself.":
        "Alegi tu toleranța de mărime, mărimea minimă, hash-ul și scanarea rapidă NTFS.",
    # scan
    "Scanning": "Scanez", "Scanning {what}": "Scanez {what}",
    "You can keep using your PC. Pause keeps your progress; Stop cancels the scan.":
        "Poți folosi PC-ul în continuare. Pauza păstrează progresul; Oprește anulează scanarea.",
    "Pause": "Pauză", "Resume": "Continuă", "Stop": "Oprește",
    "finding files": "caut fișiere", "Walking folders": "Parcurg folderele", "grouping": "grupez",
    "Grouping candidates": "Grupez candidații", "verifying": "verific", "Hashing candidate files": "Calculez hash-urile",
    "{done} of {total}": "{done} din {total}", "under a minute": "sub un minut", "about {n} min": "cam {n} min",
    "about {h} h {m} min": "cam {h} h {m} min",
    "Find files": "Găsește fișiere", "Group": "Grupează", "Verify content": "Verifică conținutul",
    "Files scanned": "Fișiere scanate", "Candidates": "Candidați", "Verified so far": "Verificat până acum",
    "Time left": "Timp rămas",
    # results
    "{size} reclaimable": "{size} recuperabil", "keep": "păstrat", "selected for cleanup": "selectat pentru curățare",
    "not selected": "neselectat", "{n} in basket": "{n} în coș", "KEEP": "PĂSTREZ", "Details": "Detalii",
    "Select a group or a file to see its copies, paths and actions.":
        "Selectează un grup sau un fișier ca să vezi copiile, căile și acțiunile.",
    "different sizes": "mărimi diferite", "{size} each": "{size} fiecare",
    "These copies belong to installed games. Removing them can break the game.":
        "Aceste copii aparțin unor jocuri instalate. Dacă le ștergi, jocul se poate strica.",
    "These copies are part of installed apps or development tools. Removing them can break the app.":
        "Aceste copii fac parte din aplicații sau unelte instalate. Dacă le ștergi, aplicația se poate strica.",
    "These copies are Windows system files. Do not remove them.":
        "Aceste copii sunt fișiere de sistem Windows. Nu le șterge.",
    "Locked until you choose Allow.": "Blocate până alegi Permite.",
    "Allow selecting these files": "Permite selectarea acestor fișiere",
    "Allowed. Copies can be added to the cleanup basket.": "Permis. Copiile pot fi adăugate în coșul de curățare.",
    "Confidence": "Încredere", "Drives": "Discuri", "Keep rule": "Regulă de păstrare", "Copies": "Copii",
    "Open folder": "Deschide folderul", "Open file": "Deschide fișierul",
    "Keep this copy instead": "Păstrează această copie", "Export": "Exportă",
    "CSV (English headers)": "CSV (antet în engleză)",
    "CSV (Romanian headers, like DupeTree 1.x)": "CSV (antet în română, ca DupeTree 1.x)", "JSON": "JSON",
    "Hide risky": "Ascunde riscante", "Over 10 MB": "Peste 10 MB", "Search names": "Caută nume",
    "Smart select": "Selecție inteligentă",
    "Adds every copy except the keeper in identical, unlocked groups":
        "Adaugă toate copiile, mai puțin cea păstrată, din grupurile identice și deblocate",
    "Identical groups": "Grupuri identice", "Identical + same name and size": "Identice + același nume și mărime",
    "Clear basket": "Golește coșul", "Keep:": "Păstrează:",
    "Nothing is deleted until you review": "Nimic nu se șterge până nu verifici", "Clear": "Golește",
    "Review cleanup": "Verifică curățarea", "{n} files scanned": "{n} fișiere scanate",
    "No duplicates yet. Run a scan from the Scan screen.": "Niciun duplicat încă. Pornește o scanare din ecranul Scanare.",
    "No groups match these filters.": "Niciun grup nu se potrivește filtrelor.",
    "Copy on {drive} (else oldest)": "Copia de pe {drive} (altfel cea mai veche)",
    "Added {n} copies to the cleanup basket.": "Am adăugat {n} copii în coșul de curățare.",
    "Nothing to add: identical, unlocked groups are already selected.":
        "Nimic de adăugat: grupurile identice și deblocate sunt deja selectate.",
    "{files} · {size} in cleanup basket": "{files} · {size} în coșul de curățare",
    "{what} are locked. Choose Allow in the details panel to select them.":
        "{what} sunt blocate. Alege Permite în panoul de detalii ca să le selectezi.",
    "Identical": "Identice", "Same name and size": "Același nume și mărime", "Similar size": "Mărime apropiată",
    "Different content": "Conținut diferit", "Game files": "Fișiere de joc", "App files": "Fișiere de aplicație",
    "System": "Sistem", "oldest": "cea mai veche", "newest": "cea mai nouă", "shortest path": "calea cea mai scurtă",
    "longest path": "calea cea mai lungă", "All types": "Toate tipurile", "Images": "Imagini", "Video": "Video",
    "Audio": "Audio", "Documents": "Documente", "Archives": "Arhive", "Program files": "Fișiere de program",
    "Other": "Altele", "Sort: largest first": "Sortare: cele mai mari", "Sort: most copies": "Sortare: cele mai multe copii",
    "Sort: name": "Sortare: nume", "Oldest copy": "Cea mai veche copie", "Newest copy": "Cea mai nouă copie",
    "Shortest path": "Calea cea mai scurtă", "Longest path": "Calea cea mai lungă",
    "Identical (full hash)": "Identice (hash complet)", "Same name and size (not hashed)": "Același nume și mărime (neverificat)",
    "Similar size (not hashed)": "Mărime apropiată (neverificat)",
    # review
    "File": "Fișier", "Modified": "Modificat",
    "The cleanup basket is empty. Tick copies on the Results screen first.":
        "Coșul de curățare e gol. Bifează mai întâi copii în ecranul Rezultate.",
    "Back to results": "Înapoi la rezultate",
    "{files} ({size}) will be moved to the Recycle Bin. The kept copy in each group stays where it is.":
        "{files} ({size}) vor fi mutate în Recycle Bin. Copia păstrată din fiecare grup rămâne la locul ei.",
    "Keeping: {path}": "Păstrez: {path}", "Move {files} ({size}) to Recycle Bin": "Mută {files} ({size}) în Recycle Bin",
    "No copy left in {n}. Every file in these groups is in the basket.":
        "Nu rămâne nicio copie în {n}. Toate fișierele din aceste grupuri sunt în coș.",
    "Keep one": "Păstrează una",
    "{n} only match by name and size. Their content was not compared.":
        "{n} se potrivesc doar după nume și mărime. Conținutul nu a fost comparat.",
    "Verify now": "Verifică acum", "Remove from basket": "Scoate din coș", "Move anyway": "Mută oricum",
    "{n} have different content from the kept copy. These are not duplicates.":
        "{n} au alt conținut decât copia păstrată. Nu sunt duplicate.",
    "I know they differ": "Știu că diferă",
    "{n} are inside games, apps or system folders. Removing them can break that software.":
        "{n} sunt în foldere de jocuri, aplicații sau sistem. Ștergerea lor poate strica acele programe.",
    "I understand": "Am înțeles",
    "Resolve or confirm every warning above to continue.": "Rezolvă sau confirmă fiecare avertisment de mai sus ca să continui.",
    "You can undo this from History while the files are in the Recycle Bin.":
        "Poți anula din Istoric cât timp fișierele sunt în Recycle Bin.",
    "{done} of {total} files": "{done} din {total} fișiere",
    # settings
    "Theme": "Temă", "System (follow Windows)": "Sistem (ca Windows)",
    "Add your own: drop a theme .json file into {path}": "Adaugă una proprie: pune un fișier .json de temă în {path}",
    "Accent colour": "Culoare de accent", "Accent {colour}": "Accent {colour}", "Custom…": "Personalizat…",
    "Theme default": "Implicit pentru temă", "Row density": "Densitate rânduri", "Compact": "Compact",
    "Comfortable": "Aerisit", "Language": "Limbă", "Scan defaults (Quick and Thorough)": "Implicit la scanare (Rapid și Complet)",
    "Reset": "Resetează", "Safety": "Siguranță",
    "Lock files inside games, apps and Windows folders until I allow them":
        "Blochează fișierele din jocuri, aplicații și Windows până le permit eu",
    "DupeTree only moves files to the Recycle Bin. It never deletes permanently on its own; "
    "drives without a Recycle Bin ask Windows first.":
        "DupeTree doar mută fișierele în Recycle Bin. Nu șterge niciodată definitiv de la sine; "
        "pe discurile fără Recycle Bin, Windows întreabă înainte.",
}
