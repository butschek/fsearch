"""Standalone Windows file search with a gzip index and a Tkinter interface."""

from __future__ import annotations

import configparser
import gzip
import io
import os
import queue
import re
import stat
import subprocess
import tempfile
import threading
import tkinter as tk
import zlib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from time import monotonic
from tkinter import filedialog, font, messagebox, ttk
from typing import NamedTuple

# Defaults and editable user-facing text

DEFAULT_MAX_RESULTS = 500
DEFAULT_MAX_AGE_DAYS = 5
SEARCH_DELAY_MS = 150
INDEX_PROGRESS_SECONDS = 2.5

PROGRAM_NAME = "fsearch"
VERSION = "1.0.1"
LAST_CHANGED = "06.12.2026"
COPYRIGHT = "© 2026 Michael Butschek"

INI_HEADER = r"""; EXAMPLE CONFIGURATION
;
; [index]
; include1 = %USERPROFILE%\Documents  ; index all my documents
; include2 = %OneDrive%               ; index my onedrive folder
; include3 = C:\Dropbox               ; index my dropbox folder
; include4 = C:\Projects              ; index my projects folder
; exclude1 = C:\Projects\Private      ; but exclude the "private" folder
;
; [config]
; max_age_days = 5                    ; days until cache update reminder
; max_results = 500                   ; number of results displayed


[index]
"""

GUIDE_MENU_LABEL = "Anleitung"
GUIDE_TITLE = f"{GUIDE_MENU_LABEL} – {PROGRAM_NAME}"
ABOUT_TITLE = f"Über {PROGRAM_NAME}"
ABOUT_TEXT = f"""{PROGRAM_NAME}
Version {VERSION} [{LAST_CHANGED}]

{COPYRIGHT}
Lizenz: GNU GPL v3

Entwickelt mit Hilfe von OpenAI ChatGPT.

Das Programm wird ohne Gewährleistung bereitgestellt, soweit das geltende Recht dies zulässt. Insbesondere werden keine Fehlerfreiheit und keine Eignung für einen bestimmten Zweck zugesichert. Für Gewährleistung und Haftung gelten die Abschnitte 15 bis 17 der Lizenz und die zwingenden gesetzlichen Vorschriften."""

# The guide includes the complete GPL text from LICENSE.
# Braced placeholders are filled in when the guide opens.
GUIDE_TEXT = r"""Anleitung für Anwender
======================

Bedienung der Suche
-------------------
Tippe unten ein Wort ein, zum Beispiel Oktober. fsearch sucht beim Tippen in Datei- und Ordnernamen. Bei mehreren Wörtern müssen alle vorkommen. Groß- und Kleinschreibung spielt keine Rolle.

Mit + suchst du ein Wort auch in den übergeordneten Ordnern. Mit - blendest du Treffer aus, wenn das Wort irgendwo im Pfad vorkommt. Anführungszeichen halten mehrere Wörter zusammen, zum Beispiel "alte Vorlagen" oder +"alte Vorlagen".

Beispiel: Oktober +Abrechnung -Bedarfsverkehr
Der Name muss Oktober enthalten. Abrechnung muss irgendwo im Pfad vorkommen. Treffer mit Bedarfsverkehr im Pfad werden ausgeblendet.

Ordner sind blau, passende Wörter gelb markiert. Ein Doppelklick öffnet die Datei oder den Ordner. Per Rechtsklick kannst du den Pfad kopieren. Bei Dateien kannst du zudem den Namen kopieren oder die Datei im Explorer markieren. Die Statusleiste zeigt die Gesamtzahl, auch wenn nur ein Teil der Treffer angezeigt wird.

Pfade festlegen
---------------
Unter Menü → Suchpfade festlegen wählst du die Ordner oder Laufwerke aus, in denen fsearch suchen soll. Beim ersten Start öffnet sich die Auswahl von selbst. Nach dem Speichern erstellt fsearch den ersten Index.

Der Index ist eine gespeicherte Liste der Datei- und Ordnerpfade. fsearch durchsucht diese Liste beim Tippen. So muss es die Ordner und Netzlaufwerke nicht bei jeder Eingabe neu durchgehen.

Index aktualisieren
-------------------
Drücke F5 oder wähle Menü → Index aktualisieren, wenn du Suchpfade geändert hast oder neue, umbenannte oder gelöschte Dateien berücksichtigen willst. Während des Scans zeigt die Statusleiste, wie viele Dateien bereits erfasst sind. Die Menüs sind bis zum Ende gesperrt.

Beim Start erinnert fsearch an die Aktualisierung, wenn der vorhandene Index älter als {default_max_age_days} Kalendertage ist (Standardeinstellung). Du kannst sofort aktualisieren oder die Erinnerung überspringen. Gibt es zu den eingerichteten Suchpfaden noch keinen Index, startet der Aufbau nach einem Hinweis automatisch.

Tastenkürzel
------------
Strg+,        Suchpfade festlegen
F5            Index aktualisieren
Strg+F        Ins Suchfeld springen
Strg+A        Inhalt des Suchfelds markieren
Esc           Suche leeren
Strg+C        Markierten Text kopieren
Strg+M        Markierten Ergebnistext als Ausschluss übernehmen
F1            Diese Anleitung öffnen
Umschalt+F1   Programminformationen öffnen


Anleitung Erweiterte Konfiguration
===================================

INI-Datei: {config_path}
INI und Index liegen neben dem Skript und haben denselben Basisnamen (.ini und .cache).

[index]
includeN = Suchordner oder Laufwerk.
excludeN = Exakter Ordnerpfad, dessen gesamter Unterbaum übersprungen wird.
N beginnt bei 1, Lücken sind erlaubt. Absolute Pfade und %VAR%-Umgebungsvariablen sind möglich. Relative Pfade beziehen sich auf das Skriptverzeichnis, ./ steht für dieses Verzeichnis. Alle konfigurierten Pfade müssen beim Scanstart existieren. Einzelne Einträge mit fehlenden Berechtigungen werden beim Scan übersprungen.
Ein Semikolon beginnt einen Kommentar am Zeilenanfang oder nach einem Leerzeichen. Pfade mit einem solchen Semikolon kannst du in doppelte Anführungszeichen setzen.

[config] (optional)
max_age_days = {default_max_age_days}     Erinnerung bei einem älteren Index, in Kalendertagen.
max_results = {default_max_results}     Höchstzahl angezeigter Treffer, die Gesamtzahl bleibt sichtbar.
Beide Einstellungen erwarten ganze Zahlen ab 1. Fehlen sie, gelten die hier gezeigten Standardwerte.

Pfadänderungen werden mit F5 in den Index übernommen. Die automatisch erzeugte INI enthält ein kommentiertes Beispiel.

Lizenz
======
{copyright}

                    GNU GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007

 Copyright (C) 2007 Free Software Foundation, Inc. <https://fsf.org/>
 Everyone is permitted to copy and distribute verbatim copies
 of this license document, but changing it is not allowed.

                            Preamble

  The GNU General Public License is a free, copyleft license for
software and other kinds of works.

  The licenses for most software and other practical works are designed
to take away your freedom to share and change the works.  By contrast,
the GNU General Public License is intended to guarantee your freedom to
share and change all versions of a program--to make sure it remains free
software for all its users.  We, the Free Software Foundation, use the
GNU General Public License for most of our software; it applies also to
any other work released this way by its authors.  You can apply it to
your programs, too.

  When we speak of free software, we are referring to freedom, not
price.  Our General Public Licenses are designed to make sure that you
have the freedom to distribute copies of free software (and charge for
them if you wish), that you receive source code or can get it if you
want it, that you can change the software or use pieces of it in new
free programs, and that you know you can do these things.

  To protect your rights, we need to prevent others from denying you
these rights or asking you to surrender the rights.  Therefore, you have
certain responsibilities if you distribute copies of the software, or if
you modify it: responsibilities to respect the freedom of others.

  For example, if you distribute copies of such a program, whether
gratis or for a fee, you must pass on to the recipients the same
freedoms that you received.  You must make sure that they, too, receive
or can get the source code.  And you must show them these terms so they
know their rights.

  Developers that use the GNU GPL protect your rights with two steps:
(1) assert copyright on the software, and (2) offer you this License
giving you legal permission to copy, distribute and/or modify it.

  For the developers' and authors' protection, the GPL clearly explains
that there is no warranty for this free software.  For both users' and
authors' sake, the GPL requires that modified versions be marked as
changed, so that their problems will not be attributed erroneously to
authors of previous versions.

  Some devices are designed to deny users access to install or run
modified versions of the software inside them, although the manufacturer
can do so.  This is fundamentally incompatible with the aim of
protecting users' freedom to change the software.  The systematic
pattern of such abuse occurs in the area of products for individuals to
use, which is precisely where it is most unacceptable.  Therefore, we
have designed this version of the GPL to prohibit the practice for those
products.  If such problems arise substantially in other domains, we
stand ready to extend this provision to those domains in future versions
of the GPL, as needed to protect the freedom of users.

  Finally, every program is threatened constantly by software patents.
States should not allow patents to restrict development and use of
software on general-purpose computers, but in those that do, we wish to
avoid the special danger that patents applied to a free program could
make it effectively proprietary.  To prevent this, the GPL assures that
patents cannot be used to render the program non-free.

  The precise terms and conditions for copying, distribution and
modification follow.

                       TERMS AND CONDITIONS

  0. Definitions.

  "This License" refers to version 3 of the GNU General Public License.

  "Copyright" also means copyright-like laws that apply to other kinds of
works, such as semiconductor masks.

  "The Program" refers to any copyrightable work licensed under this
License.  Each licensee is addressed as "you".  "Licensees" and
"recipients" may be individuals or organizations.

  To "modify" a work means to copy from or adapt all or part of the work
in a fashion requiring copyright permission, other than the making of an
exact copy.  The resulting work is called a "modified version" of the
earlier work or a work "based on" the earlier work.

  A "covered work" means either the unmodified Program or a work based
on the Program.

  To "propagate" a work means to do anything with it that, without
permission, would make you directly or secondarily liable for
infringement under applicable copyright law, except executing it on a
computer or modifying a private copy.  Propagation includes copying,
distribution (with or without modification), making available to the
public, and in some countries other activities as well.

  To "convey" a work means any kind of propagation that enables other
parties to make or receive copies.  Mere interaction with a user through
a computer network, with no transfer of a copy, is not conveying.

  An interactive user interface displays "Appropriate Legal Notices"
to the extent that it includes a convenient and prominently visible
feature that (1) displays an appropriate copyright notice, and (2)
tells the user that there is no warranty for the work (except to the
extent that warranties are provided), that licensees may convey the
work under this License, and how to view a copy of this License.  If
the interface presents a list of user commands or options, such as a
menu, a prominent item in the list meets this criterion.

  1. Source Code.

  The "source code" for a work means the preferred form of the work
for making modifications to it.  "Object code" means any non-source
form of a work.

  A "Standard Interface" means an interface that either is an official
standard defined by a recognized standards body, or, in the case of
interfaces specified for a particular programming language, one that
is widely used among developers working in that language.

  The "System Libraries" of an executable work include anything, other
than the work as a whole, that (a) is included in the normal form of
packaging a Major Component, but which is not part of that Major
Component, and (b) serves only to enable use of the work with that
Major Component, or to implement a Standard Interface for which an
implementation is available to the public in source code form.  A
"Major Component", in this context, means a major essential component
(kernel, window system, and so on) of the specific operating system
(if any) on which the executable work runs, or a compiler used to
produce the work, or an object code interpreter used to run it.

  The "Corresponding Source" for a work in object code form means all
the source code needed to generate, install, and (for an executable
work) run the object code and to modify the work, including scripts to
control those activities.  However, it does not include the work's
System Libraries, or general-purpose tools or generally available free
programs which are used unmodified in performing those activities but
which are not part of the work.  For example, Corresponding Source
includes interface definition files associated with source files for
the work, and the source code for shared libraries and dynamically
linked subprograms that the work is specifically designed to require,
such as by intimate data communication or control flow between those
subprograms and other parts of the work.

  The Corresponding Source need not include anything that users
can regenerate automatically from other parts of the Corresponding
Source.

  The Corresponding Source for a work in source code form is that
same work.

  2. Basic Permissions.

  All rights granted under this License are granted for the term of
copyright on the Program, and are irrevocable provided the stated
conditions are met.  This License explicitly affirms your unlimited
permission to run the unmodified Program.  The output from running a
covered work is covered by this License only if the output, given its
content, constitutes a covered work.  This License acknowledges your
rights of fair use or other equivalent, as provided by copyright law.

  You may make, run and propagate covered works that you do not
convey, without conditions so long as your license otherwise remains
in force.  You may convey covered works to others for the sole purpose
of having them make modifications exclusively for you, or provide you
with facilities for running those works, provided that you comply with
the terms of this License in conveying all material for which you do
not control copyright.  Those thus making or running the covered works
for you must do so exclusively on your behalf, under your direction
and control, on terms that prohibit them from making any copies of
your copyrighted material outside their relationship with you.

  Conveying under any other circumstances is permitted solely under
the conditions stated below.  Sublicensing is not allowed; section 10
makes it unnecessary.

  3. Protecting Users' Legal Rights From Anti-Circumvention Law.

  No covered work shall be deemed part of an effective technological
measure under any applicable law fulfilling obligations under article
11 of the WIPO copyright treaty adopted on 20 December 1996, or
similar laws prohibiting or restricting circumvention of such
measures.

  When you convey a covered work, you waive any legal power to forbid
circumvention of technological measures to the extent such circumvention
is effected by exercising rights under this License with respect to
the covered work, and you disclaim any intention to limit operation or
modification of the work as a means of enforcing, against the work's
users, your or third parties' legal rights to forbid circumvention of
technological measures.

  4. Conveying Verbatim Copies.

  You may convey verbatim copies of the Program's source code as you
receive it, in any medium, provided that you conspicuously and
appropriately publish on each copy an appropriate copyright notice;
keep intact all notices stating that this License and any
non-permissive terms added in accord with section 7 apply to the code;
keep intact all notices of the absence of any warranty; and give all
recipients a copy of this License along with the Program.

  You may charge any price or no price for each copy that you convey,
and you may offer support or warranty protection for a fee.

  5. Conveying Modified Source Versions.

  You may convey a work based on the Program, or the modifications to
produce it from the Program, in the form of source code under the
terms of section 4, provided that you also meet all of these conditions:

    a) The work must carry prominent notices stating that you modified
    it, and giving a relevant date.

    b) The work must carry prominent notices stating that it is
    released under this License and any conditions added under section
    7.  This requirement modifies the requirement in section 4 to
    "keep intact all notices".

    c) You must license the entire work, as a whole, under this
    License to anyone who comes into possession of a copy.  This
    License will therefore apply, along with any applicable section 7
    additional terms, to the whole of the work, and all its parts,
    regardless of how they are packaged.  This License gives no
    permission to license the work in any other way, but it does not
    invalidate such permission if you have separately received it.

    d) If the work has interactive user interfaces, each must display
    Appropriate Legal Notices; however, if the Program has interactive
    interfaces that do not display Appropriate Legal Notices, your
    work need not make them do so.

  A compilation of a covered work with other separate and independent
works, which are not by their nature extensions of the covered work,
and which are not combined with it such as to form a larger program,
in or on a volume of a storage or distribution medium, is called an
"aggregate" if the compilation and its resulting copyright are not
used to limit the access or legal rights of the compilation's users
beyond what the individual works permit.  Inclusion of a covered work
in an aggregate does not cause this License to apply to the other
parts of the aggregate.

  6. Conveying Non-Source Forms.

  You may convey a covered work in object code form under the terms
of sections 4 and 5, provided that you also convey the
machine-readable Corresponding Source under the terms of this License,
in one of these ways:

    a) Convey the object code in, or embodied in, a physical product
    (including a physical distribution medium), accompanied by the
    Corresponding Source fixed on a durable physical medium
    customarily used for software interchange.

    b) Convey the object code in, or embodied in, a physical product
    (including a physical distribution medium), accompanied by a
    written offer, valid for at least three years and valid for as
    long as you offer spare parts or customer support for that product
    model, to give anyone who possesses the object code either (1) a
    copy of the Corresponding Source for all the software in the
    product that is covered by this License, on a durable physical
    medium customarily used for software interchange, for a price no
    more than your reasonable cost of physically performing this
    conveying of source, or (2) access to copy the
    Corresponding Source from a network server at no charge.

    c) Convey individual copies of the object code with a copy of the
    written offer to provide the Corresponding Source.  This
    alternative is allowed only occasionally and noncommercially, and
    only if you received the object code with such an offer, in accord
    with subsection 6b.

    d) Convey the object code by offering access from a designated
    place (gratis or for a charge), and offer equivalent access to the
    Corresponding Source in the same way through the same place at no
    further charge.  You need not require recipients to copy the
    Corresponding Source along with the object code.  If the place to
    copy the object code is a network server, the Corresponding Source
    may be on a different server (operated by you or a third party)
    that supports equivalent copying facilities, provided you maintain
    clear directions next to the object code saying where to find the
    Corresponding Source.  Regardless of what server hosts the
    Corresponding Source, you remain obligated to ensure that it is
    available for as long as needed to satisfy these requirements.

    e) Convey the object code using peer-to-peer transmission, provided
    you inform other peers where the object code and Corresponding
    Source of the work are being offered to the general public at no
    charge under subsection 6d.

  A separable portion of the object code, whose source code is excluded
from the Corresponding Source as a System Library, need not be
included in conveying the object code work.

  A "User Product" is either (1) a "consumer product", which means any
tangible personal property which is normally used for personal, family,
or household purposes, or (2) anything designed or sold for incorporation
into a dwelling.  In determining whether a product is a consumer product,
doubtful cases shall be resolved in favor of coverage.  For a particular
product received by a particular user, "normally used" refers to a
typical or common use of that class of product, regardless of the status
of the particular user or of the way in which the particular user
actually uses, or expects or is expected to use, the product.  A product
is a consumer product regardless of whether the product has substantial
commercial, industrial or non-consumer uses, unless such uses represent
the only significant mode of use of the product.

  "Installation Information" for a User Product means any methods,
procedures, authorization keys, or other information required to install
and execute modified versions of a covered work in that User Product from
a modified version of its Corresponding Source.  The information must
suffice to ensure that the continued functioning of the modified object
code is in no case prevented or interfered with solely because
modification has been made.

  If you convey an object code work under this section in, or with, or
specifically for use in, a User Product, and the conveying occurs as
part of a transaction in which the right of possession and use of the
User Product is transferred to the recipient in perpetuity or for a
fixed term (regardless of how the transaction is characterized), the
Corresponding Source conveyed under this section must be accompanied
by the Installation Information.  But this requirement does not apply
if neither you nor any third party retains the ability to install
modified object code on the User Product (for example, the work has
been installed in ROM).

  The requirement to provide Installation Information does not include a
requirement to continue to provide support service, warranty, or updates
for a work that has been modified or installed by the recipient, or for
the User Product in which it has been modified or installed.  Access to a
network may be denied when the modification itself materially and
adversely affects the operation of the network or violates the rules and
protocols for communication across the network.

  Corresponding Source conveyed, and Installation Information provided,
in accord with this section must be in a format that is publicly
documented (and with an implementation available to the public in
source code form), and must require no special password or key for
unpacking, reading or copying.

  7. Additional Terms.

  "Additional permissions" are terms that supplement the terms of this
License by making exceptions from one or more of its conditions.
Additional permissions that are applicable to the entire Program shall
be treated as though they were included in this License, to the extent
that they are valid under applicable law.  If additional permissions
apply only to part of the Program, that part may be used separately
under those permissions, but the entire Program remains governed by
this License without regard to the additional permissions.

  When you convey a copy of a covered work, you may at your option
remove any additional permissions from that copy, or from any part of
it.  (Additional permissions may be written to require their own
removal in certain cases when you modify the work.)  You may place
additional permissions on material, added by you to a covered work,
for which you have or can give appropriate copyright permission.

  Notwithstanding any other provision of this License, for material you
add to a covered work, you may (if authorized by the copyright holders of
that material) supplement the terms of this License with terms:

    a) Disclaiming warranty or limiting liability differently from the
    terms of sections 15 and 16 of this License; or

    b) Requiring preservation of specified reasonable legal notices or
    author attributions in that material or in the Appropriate Legal
    Notices displayed by works containing it; or

    c) Prohibiting misrepresentation of the origin of that material, or
    requiring that modified versions of such material be marked in
    reasonable ways as different from the original version; or

    d) Limiting the use for publicity purposes of names of licensors or
    authors of the material; or

    e) Declining to grant rights under trademark law for use of some
    trade names, trademarks, or service marks; or

    f) Requiring indemnification of licensors and authors of that
    material by anyone who conveys the material (or modified versions of
    it) with contractual assumptions of liability to the recipient, for
    any liability that these contractual assumptions directly impose on
    those licensors and authors.

  All other non-permissive additional terms are considered "further
restrictions" within the meaning of section 10.  If the Program as you
received it, or any part of it, contains a notice stating that it is
governed by this License along with a term that is a further
restriction, you may remove that term.  If a license document contains
a further restriction but permits relicensing or conveying under this
License, you may add to a covered work material governed by the terms
of that license document, provided that the further restriction does
not survive such relicensing or conveying.

  If you add terms to a covered work in accord with this section, you
must place, in the relevant source files, a statement of the
additional terms that apply to those files, or a notice indicating
where to find the applicable terms.

  Additional terms, permissive or non-permissive, may be stated in the
form of a separately written license, or stated as exceptions;
the above requirements apply either way.

  8. Termination.

  You may not propagate or modify a covered work except as expressly
provided under this License.  Any attempt otherwise to propagate or
modify it is void, and will automatically terminate your rights under
this License (including any patent licenses granted under the third
paragraph of section 11).

  However, if you cease all violation of this License, then your
license from a particular copyright holder is reinstated (a)
provisionally, unless and until the copyright holder explicitly and
finally terminates your license, and (b) permanently, if the copyright
holder fails to notify you of the violation by some reasonable means
prior to 60 days after the cessation.

  Moreover, your license from a particular copyright holder is
reinstated permanently if the copyright holder notifies you of the
violation by some reasonable means, this is the first time you have
received notice of violation of this License (for any work) from that
copyright holder, and you cure the violation prior to 30 days after
your receipt of the notice.

  Termination of your rights under this section does not terminate the
licenses of parties who have received copies or rights from you under
this License.  If your rights have been terminated and not permanently
reinstated, you do not qualify to receive new licenses for the same
material under section 10.

  9. Acceptance Not Required for Having Copies.

  You are not required to accept this License in order to receive or
run a copy of the Program.  Ancillary propagation of a covered work
occurring solely as a consequence of using peer-to-peer transmission
to receive a copy likewise does not require acceptance.  However,
nothing other than this License grants you permission to propagate or
modify any covered work.  These actions infringe copyright if you do
not accept this License.  Therefore, by modifying or propagating a
covered work, you indicate your acceptance of this License to do so.

  10. Automatic Licensing of Downstream Recipients.

  Each time you convey a covered work, the recipient automatically
receives a license from the original licensors, to run, modify and
propagate that work, subject to this License.  You are not responsible
for enforcing compliance by third parties with this License.

  An "entity transaction" is a transaction transferring control of an
organization, or substantially all assets of one, or subdividing an
organization, or merging organizations.  If propagation of a covered
work results from an entity transaction, each party to that
transaction who receives a copy of the work also receives whatever
licenses to the work the party's predecessor in interest had or could
give under the previous paragraph, plus a right to possession of the
Corresponding Source of the work from the predecessor in interest, if
the predecessor has it or can get it with reasonable efforts.

  You may not impose any further restrictions on the exercise of the
rights granted or affirmed under this License.  For example, you may
not impose a license fee, royalty, or other charge for exercise of
rights granted under this License, and you may not initiate litigation
(including a cross-claim or counterclaim in a lawsuit) alleging that
any patent claim is infringed by making, using, selling, offering for
sale, or importing the Program or any portion of it.

  11. Patents.

  A "contributor" is a copyright holder who authorizes use under this
License of the Program or a work on which the Program is based.  The
work thus licensed is called the contributor's "contributor version".

  A contributor's "essential patent claims" are all patent claims
owned or controlled by the contributor, whether already acquired or
hereafter acquired, that would be infringed by some manner, permitted
by this License, of making, using, or selling its contributor version,
but do not include claims that would be infringed only as a
consequence of further modification of the contributor version.  For
purposes of this definition, "control" includes the right to grant
patent sublicenses in a manner consistent with the requirements of
this License.

  Each contributor grants you a non-exclusive, worldwide, royalty-free
patent license under the contributor's essential patent claims, to
make, use, sell, offer for sale, import and otherwise run, modify and
propagate the contents of its contributor version.

  In the following three paragraphs, a "patent license" is any express
agreement or commitment, however denominated, not to enforce a patent
(such as an express permission to practice a patent or covenant not to
sue for patent infringement).  To "grant" such a patent license to a
party means to make such an agreement or commitment not to enforce a
patent against the party.

  If you convey a covered work, knowingly relying on a patent license,
and the Corresponding Source of the work is not available for anyone
to copy, free of charge and under the terms of this License, through a
publicly available network server or other readily accessible means,
then you must either (1) cause the Corresponding Source to be so
available, or (2) arrange to deprive yourself of the benefit of the
patent license for this particular work, or (3) arrange, in a manner
consistent with the requirements of this License, to extend the patent
license to downstream recipients.  "Knowingly relying" means you have
actual knowledge that, but for the patent license, your conveying the
covered work in a country, or your recipient's use of the covered work
in a country, would infringe one or more identifiable patents in that
country that you have reason to believe are valid.

  If, pursuant to or in connection with a single transaction or
arrangement, you convey, or propagate by procuring conveyance of, a
covered work, and grant a patent license to some of the parties
receiving the covered work authorizing them to use, propagate, modify
or convey a specific copy of the covered work, then the patent license
you grant is automatically extended to all recipients of the covered
work and works based on it.

  A patent license is "discriminatory" if it does not include within
the scope of its coverage, prohibits the exercise of, or is
conditioned on the non-exercise of one or more of the rights that are
specifically granted under this License.  You may not convey a covered
work if you are a party to an arrangement with a third party that is
in the business of distributing software, under which you make payment
to the third party based on the extent of your activity of conveying
the work, and under which the third party grants, to any of the
parties who would receive the covered work from you, a discriminatory
patent license (a) in connection with copies of the covered work
conveyed by you (or copies made from those copies), or (b) primarily
for and in connection with specific products or compilations that
contain the covered work, unless you entered into that arrangement,
or that patent license was granted, prior to 28 March 2007.

  Nothing in this License shall be construed as excluding or limiting
any implied license or other defenses to infringement that may
otherwise be available to you under applicable patent law.

  12. No Surrender of Others' Freedom.

  If conditions are imposed on you (whether by court order, agreement or
otherwise) that contradict the conditions of this License, they do not
excuse you from the conditions of this License.  If you cannot convey a
covered work so as to satisfy simultaneously your obligations under this
License and any other pertinent obligations, then as a consequence you may
not convey it at all.  For example, if you agree to terms that obligate you
to collect a royalty for further conveying from those to whom you convey
the Program, the only way you could satisfy both those terms and this
License would be to refrain entirely from conveying the Program.

  13. Use with the GNU Affero General Public License.

  Notwithstanding any other provision of this License, you have
permission to link or combine any covered work with a work licensed
under version 3 of the GNU Affero General Public License into a single
combined work, and to convey the resulting work.  The terms of this
License will continue to apply to the part which is the covered work,
but the special requirements of the GNU Affero General Public License,
section 13, concerning interaction through a network will apply to the
combination as such.

  14. Revised Versions of this License.

  The Free Software Foundation may publish revised and/or new versions of
the GNU General Public License from time to time.  Such new versions will
be similar in spirit to the present version, but may differ in detail to
address new problems or concerns.

  Each version is given a distinguishing version number.  If the
Program specifies that a certain numbered version of the GNU General
Public License "or any later version" applies to it, you have the
option of following the terms and conditions either of that numbered
version or of any later version published by the Free Software
Foundation.  If the Program does not specify a version number of the
GNU General Public License, you may choose any version ever published
by the Free Software Foundation.

  If the Program specifies that a proxy can decide which future
versions of the GNU General Public License can be used, that proxy's
public statement of acceptance of a version permanently authorizes you
to choose that version for the Program.

  Later license versions may give you additional or different
permissions.  However, no additional obligations are imposed on any
author or copyright holder as a result of your choosing to follow a
later version.

  15. Disclaimer of Warranty.

  THERE IS NO WARRANTY FOR THE PROGRAM, TO THE EXTENT PERMITTED BY
APPLICABLE LAW.  EXCEPT WHEN OTHERWISE STATED IN WRITING THE COPYRIGHT
HOLDERS AND/OR OTHER PARTIES PROVIDE THE PROGRAM "AS IS" WITHOUT WARRANTY
OF ANY KIND, EITHER EXPRESSED OR IMPLIED, INCLUDING, BUT NOT LIMITED TO,
THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
PURPOSE.  THE ENTIRE RISK AS TO THE QUALITY AND PERFORMANCE OF THE PROGRAM
IS WITH YOU.  SHOULD THE PROGRAM PROVE DEFECTIVE, YOU ASSUME THE COST OF
ALL NECESSARY SERVICING, REPAIR OR CORRECTION.

  16. Limitation of Liability.

  IN NO EVENT UNLESS REQUIRED BY APPLICABLE LAW OR AGREED TO IN WRITING
WILL ANY COPYRIGHT HOLDER, OR ANY OTHER PARTY WHO MODIFIES AND/OR CONVEYS
THE PROGRAM AS PERMITTED ABOVE, BE LIABLE TO YOU FOR DAMAGES, INCLUDING ANY
GENERAL, SPECIAL, INCIDENTAL OR CONSEQUENTIAL DAMAGES ARISING OUT OF THE
USE OR INABILITY TO USE THE PROGRAM (INCLUDING BUT NOT LIMITED TO LOSS OF
DATA OR DATA BEING RENDERED INACCURATE OR LOSSES SUSTAINED BY YOU OR THIRD
PARTIES OR A FAILURE OF THE PROGRAM TO OPERATE WITH ANY OTHER PROGRAMS),
EVEN IF SUCH HOLDER OR OTHER PARTY HAS BEEN ADVISED OF THE POSSIBILITY OF
SUCH DAMAGES.

  17. Interpretation of Sections 15 and 16.

  If the disclaimer of warranty and limitation of liability provided
above cannot be given local legal effect according to their terms,
reviewing courts shall apply local law that most closely approximates
an absolute waiver of all civil liability in connection with the
Program, unless a warranty or assumption of liability accompanies a
copy of the Program in return for a fee.

                     END OF TERMS AND CONDITIONS

            How to Apply These Terms to Your New Programs

  If you develop a new program, and you want it to be of the greatest
possible use to the public, the best way to achieve this is to make it
free software which everyone can redistribute and change under these terms.

  To do so, attach the following notices to the program.  It is safest
to attach them to the start of each source file to most effectively
state the exclusion of warranty; and each file should have at least
the "copyright" line and a pointer to where the full notice is found.

    <one line to give the program's name and a brief idea of what it does.>
    Copyright (C) <year>  <name of author>

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see <https://www.gnu.org/licenses/>.

Also add information on how to contact you by electronic and paper mail.

  If the program does terminal interaction, make it output a short
notice like this when it starts in an interactive mode:

    <program>  Copyright (C) <year>  <name of author>
    This program comes with ABSOLUTELY NO WARRANTY; for details type `show w'.
    This is free software, and you are welcome to redistribute it
    under certain conditions; type `show c' for details.

The hypothetical commands `show w' and `show c' should show the appropriate
parts of the General Public License.  Of course, your program's commands
might be different; for a GUI interface, you would use an "about box".

  You should also get your employer (if you work as a programmer) or school,
if any, to sign a "copyright disclaimer" for the program, if necessary.
For more information on this, and how to apply and follow the GNU GPL, see
<https://www.gnu.org/licenses/>.

  The GNU General Public License does not permit incorporating your program
into proprietary programs.  If your program is a subroutine library, you
may consider it more useful to permit linking proprietary applications with
the library.  If this is what you want to do, use the GNU Lesser General
Public License instead of this License.  But first, please read
<https://www.gnu.org/licenses/why-not-lgpl.html>.
"""

# Derive both companion files from the actual script name.
SCRIPT_PATH = Path(os.path.abspath(__file__))


def configured_path(value: str, script_dir: Path) -> Path:
    """Normalize an absolute path or resolve it relative to the script directory."""
    path = Path(value)
    if path.anchor and not path.is_absolute():
        # Drive-relative paths such as C:Archive depend on the process working directory.
        raise ValueError("Bitte einen absoluten Pfad oder einen Pfad relativ zum Programm angeben.")
    return Path(os.path.normpath(script_dir / path))


def german_number(value: int) -> str:
    """Format an integer with German thousands separators."""
    return f"{value:,}".replace(",", ".")


# Index loading and in-memory search

@dataclass(frozen=True)
class IndexEntry:
    """A result path and its recorded file or directory type."""

    path: str
    is_directory: bool

    @property
    def name(self) -> str:
        # Path.name is empty for drive and share roots.
        return Path(self.path).name or self.path


@dataclass(frozen=True)
class CacheData:
    """The loaded index and its precomputed search strings."""

    entries: tuple[IndexEntry, ...]
    folded_names: tuple[str, ...]
    modified: float
    file_count: int


def load_cache(path: Path) -> CacheData:
    """Load the gzip index once so searches need no filesystem access."""
    with path.open("rb") as compressed:
        return read_cache_stream(compressed, path.parent)


def read_cache_stream(compressed, script_dir: Path) -> CacheData:
    """Read an open index without closing its underlying file handle."""
    entries = []
    seen = set()
    # Read the timestamp from the same file handle as the compressed data.
    modified = os.fstat(compressed.fileno()).st_mtime
    with gzip.open(compressed, "rt", encoding="utf-8") as source:
        for line in source:
            # Read the trailing separator before normalization strips it.
            value = line.rstrip("\r\n")
            if not value:
                continue
            if value.startswith("\ufeff") or "\0" in value:
                raise ValueError("Ungültiger Pfad im Index.")
            is_directory = value.endswith(("/", "\\"))
            full_path = str(configured_path(value, script_dir))
            # Overlapping search roots can produce duplicate records.
            key = (os.path.normcase(full_path), is_directory)
            if key not in seen:
                entries.append(IndexEntry(full_path, is_directory))
                seen.add(key)
    names = tuple(entry.name.casefold() for entry in entries)
    file_count = sum(not entry.is_directory for entry in entries)
    return CacheData(tuple(entries), names, modified, file_count)


class SearchQuery(NamedTuple):
    """Case-folded terms grouped by where they must match."""

    name_terms: tuple[str, ...]
    path_terms: tuple[str, ...]
    exclusions: tuple[str, ...]


def parse_query(query: str) -> SearchQuery:
    """Parse a query into name terms, required path terms, and exclusions."""
    groups = {"": [], "+": [], "-": []}
    position = 0
    while position < len(query):
        while position < len(query) and query[position].isspace():
            position += 1
        if position == len(query):
            break

        # Only an unquoted leading plus or minus changes the search scope.
        prefix = query[position] if query[position] in "+-" else ""
        if prefix:
            position += 1
        characters, quoted = [], False
        while position < len(query):
            character = query[position]
            if character == '"':
                quoted = not quoted
            elif character.isspace() and not quoted:
                break
            else:
                # Backslashes are literal, including inside quoted Windows paths.
                characters.append(character)
            position += 1
        term = "".join(characters).casefold()
        target = groups[prefix]
        if term and term not in target:
            target.append(term)
    return SearchQuery(tuple(groups[""]), tuple(groups["+"]), tuple(groups["-"]))


def search_cache(cache: CacheData, query: SearchQuery, limit: int) -> tuple[list[IndexEntry], int]:
    """Return up to the display limit of matches and count all matches."""
    name_terms, path_terms, exclusions = query
    if not (name_terms or path_terms or exclusions):
        return [], 0
    results, total = [], 0
    # Count all matches even after reaching the display limit.
    for entry, name in zip(cache.entries, cache.folded_names):
        if not all(term in name for term in name_terms):
            continue
        if path_terms or exclusions:
            path = entry.path.casefold()
            if not all(term in path for term in path_terms):
                continue
            if any(term in path for term in exclusions):
                continue
        total += 1
        if len(results) < limit:
            results.append(entry)
    return results, total


def match_ranges(
    text: str,
    name_terms: tuple[str, ...],
    *,
    name_start: int = 0,
    path_terms: tuple[str, ...] = (),
) -> list[tuple[int, int]]:
    """Map matching name and path terms back to spans in the original text."""
    if not (name_terms or path_terms):
        return []
    folded = text.casefold()
    # Case folding may expand one character into several, such as ß into ss.
    # Map folded offsets back to whole characters in the original text.
    positions = []
    if len(folded) != len(text):
        for index, character in enumerate(text):
            positions.extend([index] * len(character.casefold()))
    matches = []
    folded_name_start = len(text[:name_start].casefold())
    scopes = [(term, folded_name_start) for term in name_terms]
    scopes.extend((term, 0) for term in path_terms)
    for term, offset in scopes:
        if not term:
            continue
        start = folded.find(term, offset)
        while start >= 0:
            end = start + len(term)
            matches.append((positions[start], positions[end - 1] + 1) if positions else (start, end))
            start = folded.find(term, start + 1)

    merged = []
    for start, end in sorted(matches):
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


def exclusion_token(selection):
    """Format selected text as an exclusion term."""
    if "\n" in selection or "\r" in selection:
        raise ValueError("Bitte markiere einen Textabschnitt innerhalb einer einzigen Zeile.")
    text = selection.strip()
    if not text:
        return ""
    if '"' in text:
        raise ValueError("Markierungen mit Anführungszeichen können nicht übernommen werden.")
    return '-"' + text + '"' if any(c.isspace() for c in text) else "-" + text


# Configuration and index construction

def read_config(path: Path) -> configparser.ConfigParser:
    """Read the INI file, allowing it to be absent on first launch."""
    # Disable INI interpolation so Windows environment variables remain literal here.
    config = configparser.ConfigParser(interpolation=None)
    try:
        with path.open("r", encoding="utf-8-sig") as source:
            config.read_file(source)
    except FileNotFoundError:
        pass
    return config


def path_options(config, prefix):
    """Return numbered path options in numeric order."""
    if not config.has_section("index"):
        return []
    matches = []
    for key, value in config["index"].items():
        if key.startswith(prefix):
            number = key[len(prefix):]
            if not re.fullmatch(r"[1-9][0-9]*", number):
                raise ValueError(f"Ungültiger Eintrag {key} in [index]. Beispiel: {prefix}1")
            matches.append((int(number), key, ini_value(value)))
    return [(key, value) for _, key, value in sorted(matches)]


def ini_value(value):
    """Strip an inline comment unless the semicolon is part of a quoted path."""
    quoted = re.fullmatch(r'"([^"]*)"\s*(?:;.*)?', value)
    if quoted:
        return quoted.group(1)
    return re.split(r"\s+;", value, maxsplit=1)[0].rstrip()


def read_positive_setting(config, key, legacy_section, default):
    """Read a positive setting, with fallback to its previous INI section."""
    value = config.get("config", key, fallback=None)
    if value is None:
        value = config.get(legacy_section, key, fallback=str(default))
    message = f"{key} in [config] muss eine ganze Zahl ab 1 sein."
    try:
        limit = int(ini_value(value))
    except ValueError:
        raise ValueError(message) from None
    if limit < 1:
        raise ValueError(message)
    return limit


def result_limit(config):
    return read_positive_setting(config, "max_results", "search", DEFAULT_MAX_RESULTS)


def cache_age_limit(config):
    return read_positive_setting(config, "max_age_days", "index", DEFAULT_MAX_AGE_DAYS)


def cache_needs_refresh(modified: float, today: date, limit: int) -> bool:
    """Check the index age in local calendar days."""
    indexed_on = datetime.fromtimestamp(modified).date()
    return (today - indexed_on).days > limit


def save_includes(path, paths):
    """Save the include paths and preserve other settings."""
    config = read_config(path)
    if not config.has_section("index"):
        config.add_section("index")
    for key in list(config["index"]):
        if key.startswith("include"):
            config.remove_option("index", key)
    for number, value in enumerate(paths, start=1):
        if re.search(r"\s+;", value):
            value = f'"{value}"'
        config.set("index", f"include{number}", value)
    # Migrate older settings without overriding keys already set in [config].
    for section, key in (("index", "max_age_days"), ("search", "max_results")):
        if not config.has_option(section, key):
            continue
        if not config.has_section("config"):
            config.add_section("config")
        if not config.has_option("config", key):
            config.set("config", key, config.get(section, key))
        config.remove_option(section, key)
    if config.has_section("search") and not config["search"]:
        config.remove_section("search")

    # Replace the INI file only after the new contents have been written.
    output = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, prefix=path.name + ".", suffix=".tmp",
        delete=False,
    )
    temporary = Path(output.name)
    try:
        with output:
            output.write(INI_HEADER.rpartition("[index]\n")[0])
            config.write(output)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def checked_paths(config, script_dir):
    """Validate all configured roots and exclusions before opening the temporary file."""
    includes = []
    excludes = set()
    problems = []
    for prefix in ("include", "exclude"):
        for key, value in path_options(config, prefix):
            try:
                if not value:
                    raise ValueError("Es wurde kein Pfad angegeben.")
                # Expand variables only in INI values, never in scanned paths.
                expanded = re.sub(
                    r"%([^%]+)%",
                    lambda match: os.environ.get(match.group(1), match.group(0)),
                    value,
                )
                path = configured_path(expanded, script_dir)
                # Use stat to distinguish a missing path from a permissions error.
                if not stat.S_ISDIR(path.stat().st_mode):
                    raise ValueError("Der Pfad muss ein Ordner sein.")
            except (OSError, ValueError) as error:
                problems.append(f"{key} = {value}\n  {error}")
                continue
            if prefix == "include":
                includes.append((path, not Path(expanded).is_absolute()))
            else:
                excludes.add(Path(os.path.normcase(path)))
    if problems:
        raise ValueError("Bitte prüfe diese Einträge in der INI-Datei:\n\n" + "\n\n".join(problems))
    if not includes:
        raise ValueError("Bitte füge zuerst unter Menü → Suchpfade festlegen einen Ordner hinzu.")
    return includes, excludes


def scan_paths(root, excluded, generated):
    """Yield files and readable directories, including empty directories."""
    # An explicit search root can also be inside an excluded directory.
    root_key = Path(os.path.normcase(root))
    if root_key in excluded or any(parent in excluded for parent in root_key.parents):
        return

    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as scan:
                entries = list(scan)
        except (PermissionError, FileNotFoundError):
            if directory == root:
                # Keep the old index if an entire search root becomes unavailable.
                raise
            continue

        # Record a directory only after it has been read successfully.
        yield directory, True
        children = []
        for entry in entries:
            path = Path(entry.path)
            key = Path(os.path.normcase(path))
            if key in generated or key in excluded:
                continue
            try:
                info = entry.stat(follow_symlinks=False)
                is_link = stat.S_ISLNK(info.st_mode)
                is_directory = entry.is_dir() if is_link else stat.S_ISDIR(info.st_mode)
                is_file = entry.is_file() if is_link and not is_directory else stat.S_ISREG(info.st_mode)
            except (PermissionError, FileNotFoundError):
                continue

            if not is_directory:
                if is_file:
                    yield path, False
                continue
            # List junctions and directory symlinks without following them.
            attributes = getattr(info, "st_file_attributes", 0)
            if is_link or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                yield path, True
            else:
                children.append(path)
        # An explicit stack also handles trees that exceed Python's recursion limit.
        pending.extend(reversed(children))


def iter_index_lines(includes, excluded, generated, script_dir):
    """Serialize each path, using a trailing separator for directory records."""
    for root, relative in includes:
        for path, is_directory in scan_paths(root, excluded, generated):
            value = os.path.relpath(path, script_dir) if relative else str(path)
            if is_directory and not value.endswith(("/", "\\")):
                value += os.sep
            yield value + "\n", is_directory


def write_index(output_file, lines, report_progress):
    """Write the gzip stream and throttle progress reports for files."""
    file_count = last_reported = 0
    next_report = monotonic() + INDEX_PROGRESS_SECONDS
    # Omit the optional filename and timestamp from the gzip header.
    with io.TextIOWrapper(
        gzip.GzipFile(filename="", mode="wb", fileobj=output_file, compresslevel=9, mtime=0),
        encoding="utf-8",
        newline="\n",
    ) as output:
        for line, is_directory in lines:
            output.write(line)
            if report_progress is None or is_directory:
                continue
            file_count += 1
            now = monotonic()
            if now >= next_report:
                report_progress(file_count)
                last_reported = file_count
                next_report = now + INDEX_PROGRESS_SECONDS
    if report_progress is not None and file_count != last_reported:
        report_progress(file_count)


def rebuild_cache(cache_path, config, report_progress=None):
    """Build and validate a temporary index before replacing the current one."""
    script_dir = cache_path.parent
    includes, excluded = checked_paths(config, script_dir)
    temporary = cache_path.with_suffix(".cache.tmp")
    generated = {Path(os.path.normcase(path)) for path in (cache_path, temporary)}

    try:
        temporary.unlink(missing_ok=True)
    except OSError as error:
        raise OSError(
            f"Die temporäre Indexdatei konnte nicht gelöscht werden:\n{temporary}\n\n"
            "Schließe andere Programme, die die Datei verwenden, oder prüfe deine Zugriffsrechte. "
            "Starte danach die Indexierung erneut.\n\n"
            f"{error}"
        ) from error

    # Exclusive creation prevents separate instances from writing the same temporary file.
    try:
        raw = temporary.open("x+b")
    except FileExistsError as error:
        raise OSError(
            f"{temporary.name} wird bereits verwendet. Warte auf die laufende Aktualisierung."
        ) from error

    try:
        with raw:
            lines = iter_index_lines(includes, excluded, generated, script_dir)
            write_index(raw, lines, report_progress)
            # Validate through the same handle before making the file available for replacement.
            raw.seek(0)
            cache = read_cache_stream(raw, script_dir)
        os.replace(temporary, cache_path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            # Keep the original error if temporary-file cleanup also fails.
            pass
        raise
    return cache


# Tkinter interface

class SearchApp:
    """Manage the window, user settings, and background index updates."""

    def __init__(self, root):
        self.root = root
        self.config_path = SCRIPT_PATH.with_suffix(".ini")
        self.cache_path = SCRIPT_PATH.with_suffix(".cache")
        self.max_results = DEFAULT_MAX_RESULTS
        self.cache = None
        self.displayed_entries = []
        self.search_job = None
        self.update_running = False
        self.update_messages = queue.Queue()
        self.context_entry = None
        self.query = tk.StringVar()
        self.status = tk.StringVar(value="Index wird geladen …")
        self.update_notice = tk.StringVar()

        root.title(f"{SCRIPT_PATH.stem} – Dateisuche")
        root.geometry("1000x640")
        root.minsize(520, 300)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.build_menu()
        self.build_widgets()
        self.context_menu = tk.Menu(root, tearoff=False)
        self.primary_action_font = font.nametofont("TkMenuFont", root=root).copy()
        self.primary_action_font.configure(weight="bold")
        self.bind_shortcuts()
        self.query.trace_add("write", self.schedule_search)
        root.after_idle(self.initial_load)

    def build_menu(self):
        menu = tk.Menu(self.root)
        actions_menu = tk.Menu(menu, tearoff=False)
        actions_menu.add_command(
            label="Index aktualisieren", accelerator="F5", command=self.start_update,
        )
        actions_menu.add_command(
            label="Suchpfade festlegen", accelerator="Strg+,", command=self.show_paths,
        )
        actions_menu.add_separator()
        actions_menu.add_command(label="Beenden", command=self.root.destroy)
        menu.add_cascade(label="Menü", menu=actions_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label=GUIDE_MENU_LABEL, accelerator="F1", command=self.show_help)
        help_menu.add_command(label=ABOUT_TITLE, accelerator="Umschalt+F1",
                              command=self.show_about)
        menu.add_cascade(label="Hilfe", menu=help_menu)
        self.menu = menu
        self.root.config(menu=menu)

    def build_widgets(self):
        """Build the selectable results area, search field, and status bar."""
        area = ttk.Frame(self.root, padding=(10, 10, 10, 4))
        area.grid(row=0, column=0, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        self.results = tk.Text(
            area, wrap="none", state="disabled", exportselection=False,
            font=("Consolas", 10), cursor="arrow", padx=5, pady=5,
        )
        self.directory_font = font.Font(root=self.root, font=self.results.cget("font"))
        self.directory_font.configure(weight="bold")
        self.results.tag_configure("directory", font=self.directory_font, foreground="#174EA6")
        self.results.tag_configure("match", background="#FFE66D")
        self.results.tag_raise("sel")
        self.results.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(area, orient="vertical", command=self.results.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=self.results.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.results.config(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

        search_row = ttk.Frame(self.root, padding=(10, 6))
        search_row.grid(row=1, column=0, sticky="ew")
        search_row.columnconfigure(1, weight=1)
        ttk.Label(search_row, text="Suche:").grid(row=0, column=0, padx=(0, 8))
        self.entry = ttk.Entry(search_row, textvariable=self.query, state="disabled")
        self.entry.grid(row=0, column=1, sticky="ew")

        ttk.Separator(self.root).grid(row=2, column=0, sticky="ew")
        status_row = ttk.Frame(self.root, padding=(10, 5))
        status_row.grid(row=3, column=0, sticky="ew")
        status_row.columnconfigure(0, weight=1)
        ttk.Label(status_row, textvariable=self.status, anchor="w").grid(row=0, column=0, sticky="ew")
        ttk.Label(status_row, textvariable=self.update_notice).grid(row=0, column=1, padx=(10, 0))

    def show_paths(self, *, first_run=False):
        """Edit search roots in a dialog and apply changes only on save."""
        try:
            config = read_config(self.config_path)
            paths = [value for _, value in path_options(config, "include")]
        except (OSError, ValueError, configparser.Error) as error:
            messagebox.showerror("Suchpfade", str(error), parent=self.root)
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Suchpfade")
        dialog.transient(self.root)
        dialog.minsize(480, 250)
        dialog.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, weight=1)
        area = ttk.Frame(dialog, padding=10)
        area.grid(sticky="nsew")
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        items = tk.Listbox(area, selectmode="extended", exportselection=False)
        items.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(area, command=items.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        items.config(yscrollcommand=scroll.set)
        for value in paths:
            items.insert("end", value)

        def add_folder():
            path = filedialog.askdirectory(parent=dialog, mustexist=True)
            if path:
                # The folder picker may return forward slashes on Windows.
                items.insert("end", os.path.normpath(path))

        def remove_selected():
            # Delete in reverse order so earlier indices stay valid.
            for index in reversed(items.curselection()):
                items.delete(index)

        def save():
            paths_to_save = items.get(0, "end")
            if first_run and not any(paths_to_save):
                messagebox.showinfo("Suchordner auswählen", "Bitte füge mindestens einen Ordner hinzu.",
                                    parent=dialog)
                return
            try:
                save_includes(self.config_path, paths_to_save)
            except (OSError, ValueError, configparser.Error) as error:
                messagebox.showerror("Suchpfade konnten nicht gespeichert werden", str(error),
                                     parent=dialog)
                return
            dialog.destroy()
            if first_run:
                self.start_update()
            elif not self.update_running:
                self.update_notice.set("Suchpfade gespeichert. F5 erstellt den Index neu.")

        buttons = ttk.Frame(area)
        buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(buttons, text="Hinzufügen …", command=add_folder).pack(side="left")
        ttk.Button(buttons, text="Entfernen", command=remove_selected).pack(side="left", padx=5)
        save_label = "Speichern und Index erstellen" if first_run else "Speichern"
        ttk.Button(buttons, text=save_label, command=save).pack(side="right")
        ttk.Button(buttons, text="Abbrechen", command=dialog.destroy).pack(side="right", padx=5)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.grab_set()
        items.focus_set()

    def build_context_menu(self, entry):
        """Build the actions available for this type of result."""
        self.context_menu.delete(0, "end")
        label = "Ordner öffnen" if entry.is_directory else "Datei öffnen"
        self.context_menu.add_command(
            label=label, command=self.open_target, font=self.primary_action_font,
        )
        if not entry.is_directory:
            self.context_menu.add_command(
                label="Im Explorer markieren",
                command=lambda: self.open_target(select_in_explorer=True),
            )
            self.context_menu.add_command(label="Dateiname kopieren", command=self.copy_filename)
        self.context_menu.add_command(label="Pfad kopieren", command=self.copy_path)

    def bind_shortcuts(self):
        """Bind application shortcuts without overriding normal text editing."""
        def menu_shortcut(command):
            def invoke(_event):
                if not self.update_running:
                    command()
                return "break"

            return invoke

        for key, command in (
            ("<Control-comma>", self.show_paths),
            ("<F1>", self.show_help),
            ("<Shift-F1>", self.show_about),
        ):
            self.root.bind(key, menu_shortcut(command))
        self.root.bind("<F5>", self.start_update)
        self.root.bind("<Control-f>", self.focus_search)
        self.root.bind("<Control-F>", self.focus_search)
        self.root.bind("<Escape>", self.clear_search)
        self.root.bind("<Control-m>", self.add_exclusion)
        self.root.bind("<Control-M>", self.add_exclusion)
        self.entry.bind("<Control-a>", self.select_query)
        self.entry.bind("<Control-A>", self.select_query)
        self.results.bind("<Control-c>", self.copy_selection)
        self.results.bind("<Control-C>", self.copy_selection)
        self.results.bind("<Double-Button-1>", self.double_click)
        self.results.bind("<Button-3>", self.right_click)

    def initial_load(self):
        """Load settings and the index, then handle setup or refresh prompts."""
        has_search_paths = None
        index_missing = False
        max_age_days = DEFAULT_MAX_AGE_DAYS
        try:
            config = read_config(self.config_path)
            self.max_results = result_limit(config)
            max_age_days = cache_age_limit(config)
            has_search_paths = any(value for _, value in path_options(config, "include"))
        except (OSError, ValueError, configparser.Error) as error:
            messagebox.showerror("Konfiguration", str(error), parent=self.root)
        try:
            self.install_cache(load_cache(self.cache_path))
        except FileNotFoundError:
            index_missing = True
            self.status.set("Kein Index vorhanden.")
        except (OSError, EOFError, ValueError, zlib.error) as error:
            self.status.set(self.cache_status())
            messagebox.showerror(
                "Index nicht verfügbar",
                f"Der Index konnte nicht geladen werden:\n{self.cache_path}\n\n{error}\n\n"
                "Bitte erstelle den Index mit F5 neu.", parent=self.root,
            )
        self.entry.focus_set()
        if has_search_paths is False:
            messagebox.showinfo(
                "Suchordner auswählen",
                "Wähle die Ordner aus, in denen fsearch suchen soll. "
                "Nach dem Speichern wird der Suchindex automatisch erstellt.",
                parent=self.root,
            )
            self.show_paths(first_run=True)
        elif has_search_paths and index_missing:
            messagebox.showinfo(
                "Index wird erstellt",
                "Für deine Suchpfade gibt es noch keinen Index. Die Indexierung beginnt jetzt.",
                parent=self.root,
            )
            self.start_update()
        elif self.cache is not None and cache_needs_refresh(
            self.cache.modified, date.today(), max_age_days
        ):
            self.show_refresh_reminder()

    def show_refresh_reminder(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Suchindex erneuern")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        content = ttk.Frame(dialog, padding=16)
        content.pack()
        last_update = datetime.fromtimestamp(self.cache.modified).strftime("%d.%m.%Y")
        ttk.Label(
            content, wraplength=320, justify="left",
            text=f"Der Suchindex wurde zuletzt am {last_update} erstellt. "
                 "Möchtest du ihn jetzt erneuern?",
        ).pack(anchor="w", pady=(0, 12))

        def renew():
            dialog.destroy()
            self.start_update()

        buttons = ttk.Frame(content)
        buttons.pack(anchor="e")
        ttk.Button(buttons, text="Überspringen", command=dialog.destroy).pack(side="left", padx=(0, 6))
        renew_button = ttk.Button(buttons, text="Jetzt erneuern", command=renew)
        renew_button.pack(side="left")
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.grab_set()
        renew_button.focus_set()

    def install_cache(self, cache):
        """Install a validated index and rerun the active query."""
        self.cache = cache
        self.entry.config(state="normal")
        self.perform_search()

    def cache_status(self):
        if self.cache is None:
            return "Kein gültiger Index verfügbar. Bitte mit F5 aktualisieren."
        timestamp = datetime.fromtimestamp(self.cache.modified).strftime("%d.%m.%Y %H:%M Uhr")
        files = "Datei" if self.cache.file_count == 1 else "Dateien"
        return f"{german_number(self.cache.file_count)} {files} im Index | Stand: {timestamp}"

    def schedule_search(self, *_args):
        """Debounce edits before searching the in-memory index."""
        if self.search_job is not None:
            self.root.after_cancel(self.search_job)
        self.search_job = self.root.after(SEARCH_DELAY_MS, self.perform_search)

    def perform_search(self):
        """Render results and the total without accessing the filesystem."""
        if self.search_job is not None:
            self.root.after_cancel(self.search_job)
            self.search_job = None
        query = self.query.get()
        if self.cache is None or not query.strip():
            self.render_results([])
            if not self.update_running:
                self.status.set(self.cache_status())
            return
        terms = parse_query(query)
        entries, total = search_cache(self.cache, terms, self.max_results)
        self.render_results(entries, terms.name_terms, terms.path_terms)
        if self.update_running:
            return
        if total == 0:
            status_text = "Keine Suchergebnisse gefunden"
        elif total > self.max_results:
            status_text = (f"{german_number(total)} Suchergebnisse gefunden, die ersten "
                           f"{german_number(self.max_results)} werden angezeigt")
        else:
            status_text = f"{german_number(total)} Suchergebnisse werden angezeigt"
        self.status.set(status_text)

    def render_results(self, entries, name_terms=(), path_terms=()):
        """Render selectable results, with one stored entry per text line."""
        self.displayed_entries = list(entries)
        self.context_entry = None
        # Keep the results read-only outside rendering.
        self.results.config(state="normal")
        self.results.delete("1.0", "end")
        # Tk accepts alternating text and tag lists, avoiding manual Unicode offsets.
        chunks = []
        for entry in entries:
            if chunks:
                chunks.extend(("\n", ()))
            tags = ("directory",) if entry.is_directory else ()
            path = entry.path
            if entry.is_directory and not path.endswith(os.sep):
                path += os.sep
            name_start = len(entry.path) - len(entry.name)
            ranges = match_ranges(
                entry.path, name_terms, name_start=name_start, path_terms=path_terms,
            )
            previous = 0
            for start, end in ranges:
                chunks.extend((path[previous:start], tags, path[start:end], (*tags, "match")))
                previous = end
            chunks.extend((path[previous:], tags))
        if chunks:
            self.results.insert("1.0", *chunks)
        self.results.config(state="disabled")
        self.results.yview_moveto(0)
        self.results.xview_moveto(0)

    # Selection and file actions

    def entry_at_event(self, event):
        """Find the result under the pointer, ignoring empty space."""
        line = int(self.results.index(f"@{event.x},{event.y}").split(".")[0])
        if not 1 <= line <= len(self.displayed_entries):
            return None
        # Text.index() can return the last line even when the pointer is below it.
        bounds = self.results.dlineinfo(f"{line}.0")
        if bounds is None:
            return None
        x, y, width, height = bounds[:4]
        if not (x <= event.x < x + width and y <= event.y < y + height):
            return None
        return self.displayed_entries[line - 1]

    def double_click(self, event):
        if self.update_running:
            return "break"
        entry = self.entry_at_event(event)
        if entry:
            self.open_target(entry)
        return "break"

    def right_click(self, event):
        if self.update_running:
            return "break"
        self.context_entry = self.entry_at_event(event)
        if self.context_entry:
            self.build_context_menu(self.context_entry)
            try:
                self.context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.context_menu.grab_release()
        return "break"

    def open_target(self, entry=None, *, select_in_explorer=False):
        """Validate and open a result or select it in Explorer."""
        entry = entry or self.context_entry
        if entry is None:
            return
        target = Path(entry.path)
        is_directory = entry.is_directory
        try:
            info = os.stat(target)
            # Check the type without opening file contents or hiding permission errors.
            if is_directory and not stat.S_ISDIR(info.st_mode):
                raise OSError("Das Ziel ist kein Verzeichnis.")
            if not is_directory and not stat.S_ISREG(info.st_mode):
                raise OSError("Das Ziel ist keine Datei.")
            if select_in_explorer:
                # Pass separate arguments without using a shell.
                subprocess.Popen(["explorer.exe", "/select,", str(target)])
            else:
                os.startfile(target)
        except (OSError, ValueError) as error:
            messagebox.showerror(
                "Ziel konnte nicht geöffnet werden",
                f"Die Datei oder das Verzeichnis konnte nicht geöffnet werden:\n{target}\n\n"
                f"{error}\n\nMöglicherweise wurde das Ziel verschoben oder gelöscht, "
                "oder es fehlen Zugriffsrechte. Bitte aktualisiere gegebenenfalls den Suchindex.",
                parent=self.root,
            )

    def clipboard(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def copy_path(self):
        if self.context_entry:
            self.clipboard(self.context_entry.path)

    def copy_filename(self):
        if self.context_entry:
            self.clipboard(self.context_entry.name)

    def copy_selection(self, event=None):
        """Support copying from the read-only text widget."""
        try:
            self.clipboard(self.results.get("sel.first", "sel.last"))
        except tk.TclError:
            pass  # No selected text.
        return "break"

    def add_exclusion(self, event=None):
        """Append the selected text as an exclusion and focus the search field."""
        try:
            selection = self.results.get("sel.first", "sel.last")
        except tk.TclError:
            return "break"
        try:
            token = exclusion_token(selection)
        except ValueError as error:
            messagebox.showinfo("Ausschluss übernehmen", str(error), parent=self.root)
            return "break"
        if token and self.cache is not None:
            current = self.query.get().rstrip()
            # Close any unfinished quote before appending a separate exclusion.
            if current.count('"') % 2:
                current += '"'
            self.query.set((current + " " + token).lstrip())
            self.perform_search()
            self.focus_search()
            self.entry.icursor("end")
        return "break"

    def focus_search(self, event=None):
        self.entry.focus_set()
        return "break"

    def clear_search(self, event=None):
        self.query.set("")
        self.perform_search()
        self.focus_search()
        return "break"

    def select_query(self, event=None):
        self.entry.selection_range(0, "end")
        return "break"

    # Background indexing; only the main thread accesses Tkinter.

    def start_update(self, event=None):
        """Start at most one background index update for this window."""
        if self.update_running:
            return "break"
        self.update_running = True
        for label in ("Menü", "Hilfe"):
            self.menu.entryconfig(label, state="disabled")
        self.update_notice.set("")
        self.show_index_progress(0)
        # Let the worker finish writing its temporary file if the window closes.
        threading.Thread(target=self.update_worker).start()
        self.root.after(100, self.poll_update)
        return "break"

    def show_index_progress(self, count):
        files = "Datei" if count == 1 else "Dateien"
        self.status.set(f"Index wird erstellt … {german_number(count)} {files} erfasst")

    def update_worker(self):
        """Send progress and results to the UI through a queue."""
        try:
            config = read_config(self.config_path)
            limit = result_limit(config)
            cache = rebuild_cache(
                self.cache_path, config,
                report_progress=lambda count: self.update_messages.put(("progress", count)),
            )
        except Exception as error:
            # Forward worker errors to the UI without replacing the loaded index.
            self.update_messages.put(("error", str(error)))
        else:
            self.update_messages.put(("done", (cache, limit)))

    def poll_update(self):
        """Process worker messages on the UI thread and unlock the menus at completion."""
        try:
            event, payload = self.update_messages.get_nowait()
        except queue.Empty:
            self.root.after(100, self.poll_update)
            return
        if event == "progress":
            self.show_index_progress(payload)
            self.root.after(100, self.poll_update)
            return
        self.update_running = False
        for label in ("Menü", "Hilfe"):
            self.menu.entryconfig(label, state="normal")
        if event == "done":
            cache, self.max_results = payload
            self.install_cache(cache)
        else:
            self.perform_search()
            messagebox.showerror(
                "Index konnte nicht aktualisiert werden",
                f"{payload}\n\nDie bisher geladenen Daten bleiben erhalten.", parent=self.root,
            )

    # Help and About dialogs

    def show_help(self):
        self.show_text_dialog(GUIDE_TITLE, GUIDE_TEXT.format(
            config_path=self.config_path,
            default_max_age_days=DEFAULT_MAX_AGE_DAYS,
            default_max_results=DEFAULT_MAX_RESULTS,
            copyright=COPYRIGHT,
        ))

    def show_text_dialog(self, title, content):
        """Display a scrollable, selectable help text."""
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.minsize(420, 260)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        area = ttk.Frame(dialog, padding=10)
        area.grid(sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        body = tk.Text(area, wrap="word", width=82, height=24, font=("Consolas", 10))
        body.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(area, command=body.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        body.configure(yscrollcommand=scroll.set)
        body.insert("1.0", content)
        body.configure(state="disabled")
        ttk.Button(area, text="Schließen", command=dialog.destroy).grid(
            row=1, column=0, sticky="e", pady=(8, 0)
        )
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.grab_set()
        body.focus_set()

    def show_about(self):
        messagebox.showinfo(ABOUT_TITLE, ABOUT_TEXT, parent=self.root)


# Program entry point

def main():
    root = tk.Tk()
    if os.name != "nt":
        root.withdraw()
        messagebox.showerror("Dateisuche", "Dieses Programm ist für Windows vorgesehen.", parent=root)
        root.destroy()
        return 1
    SearchApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
