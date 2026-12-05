"""Pure-Python transformation engine for Minecraft multi-loader mod templates.

Operates completely in-memory on ``dict[str, bytes]`` so it runs identically
on local disk archives, standalone CLI remote fetches, and in-browser Pyodide.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import io
import json
from pathlib import PurePosixPath
import re
from typing import Any
import zipfile

SUPPORTED_LOADERS = ("neoforge", "forge", "fabric")
DEFAULT_LOADERS = ("neoforge", "fabric")

SUPPORTED_VERSION_SCHEMAS = ("zerover", "semver", "calver", "custom")

CALVER_PRESETS = (
    "YYYY.0M.0D",
    "YYYY.MM.DD",
    "YY.0M",
    "YY.0M.MICRO",
    "YYYY.MINOR",
    "YYYY.MINOR.MICRO",
    "YYYY.0W",
)

SUPPORTED_LICENSES = (
    "MIT",
    "CC0-1.0",
    "Apache-2.0",
    "LGPL-3.0-only",
    "GPL-3.0-only",
    "ARR",
    "Custom",
)

_LICENSE_ALIASES = {
    "mit": "MIT",
    "cc0": "CC0-1.0",
    "cc0-1.0": "CC0-1.0",
    "apache": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache2": "Apache-2.0",
    "lgpl": "LGPL-3.0-only",
    "lgpl-3.0": "LGPL-3.0-only",
    "lgpl-3.0-only": "LGPL-3.0-only",
    "gpl": "GPL-3.0-only",
    "gpl-3.0": "GPL-3.0-only",
    "gpl-3.0-only": "GPL-3.0-only",
    "arr": "ARR",
    "all-rights-reserved": "ARR",
    "all rights reserved": "ARR",
    "custom": "Custom",
}

JAVA_KEYWORDS = frozenset(
    {
        "abstract",
        "assert",
        "boolean",
        "break",
        "byte",
        "case",
        "catch",
        "char",
        "class",
        "const",
        "continue",
        "default",
        "do",
        "double",
        "else",
        "enum",
        "extends",
        "final",
        "finally",
        "float",
        "for",
        "goto",
        "if",
        "implements",
        "import",
        "instanceof",
        "int",
        "interface",
        "long",
        "native",
        "new",
        "package",
        "private",
        "protected",
        "public",
        "return",
        "short",
        "static",
        "strictfp",
        "super",
        "switch",
        "synchronized",
        "this",
        "throw",
        "throws",
        "transient",
        "try",
        "void",
        "volatile",
        "while",
        "true",
        "false",
        "null",
        "_",
    }
)

_BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".jar",
        ".zip",
        ".gz",
        ".tar",
        ".xz",
        ".lzma",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".class",
        ".jks",
        ".ogg",
        ".wav",
        ".mp3",
        ".pyd",
        ".pyc",
        ".pyo",
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
    }
)

_GENERATOR_EXACT_PATHS = frozenset({"init.py"})
_GENERATOR_PREFIXES = ("generator/", "docs/", "__pycache__/")

_MIT_TEMPLATE = """MIT License

Copyright (c) {year} {authors}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

_ARR_TEMPLATE = """Copyright (c) {year} {authors}

All rights reserved.

No part of this project, including source code, compiled binaries, assets,
and documentation, may be reproduced, distributed, modified, or transmitted
in any form or by any means without the prior written permission of the
copyright holder(s).
"""

_CC0_1_0_TEXT = 'Creative Commons Legal Code\n\nCC0 1.0 Universal\n\n    CREATIVE COMMONS CORPORATION IS NOT A LAW FIRM AND DOES NOT PROVIDE\n    LEGAL SERVICES. DISTRIBUTION OF THIS DOCUMENT DOES NOT CREATE AN\n    ATTORNEY-CLIENT RELATIONSHIP. CREATIVE COMMONS PROVIDES THIS\n    INFORMATION ON AN "AS-IS" BASIS. CREATIVE COMMONS MAKES NO WARRANTIES\n    REGARDING THE USE OF THIS DOCUMENT OR THE INFORMATION OR WORKS\n    PROVIDED HEREUNDER, AND DISCLAIMS LIABILITY FOR DAMAGES RESULTING FROM\n    THE USE OF THIS DOCUMENT OR THE INFORMATION OR WORKS PROVIDED\n    HEREUNDER.\n\nStatement of Purpose\n\nThe laws of most jurisdictions throughout the world automatically confer\nexclusive Copyright and Related Rights (defined below) upon the creator\nand subsequent owner(s) (each and all, an "owner") of an original work of\nauthorship and/or a database (each, a "Work").\n\nCertain owners wish to permanently relinquish those rights to a Work for\nthe purpose of contributing to a commons of creative, cultural and\nscientific works ("Commons") that the public can reliably and without fear\nof later claims of infringement build upon, modify, incorporate in other\nworks, reuse and redistribute as freely as possible in any form whatsoever\nand for any purposes, including without limitation commercial purposes.\nThese owners may contribute to the Commons to promote the ideal of a free\nculture and the further production of creative, cultural and scientific\nworks, or to gain reputation or greater distribution for their Work in\npart through the use and efforts of others.\n\nFor these and/or other purposes and motivations, and without any\nexpectation of additional consideration or compensation, the person\nassociating CC0 with a Work (the "Affirmer"), to the extent that he or she\nis an owner of Copyright and Related Rights in the Work, voluntarily\nelects to apply CC0 to the Work and publicly distribute the Work under its\nterms, with knowledge of his or her Copyright and Related Rights in the\nWork and the meaning and intended legal effect of CC0 on those rights.\n\n1. Copyright and Related Rights. A Work made available under CC0 may be\nprotected by copyright and related or neighboring rights ("Copyright and\nRelated Rights"). Copyright and Related Rights include, but are not\nlimited to, the following:\n\n  i. the right to reproduce, adapt, distribute, perform, display,\n     communicate, and translate a Work;\n ii. moral rights retained by the original author(s) and/or performer(s);\niii. publicity and privacy rights pertaining to a person\'s image or\n     likeness depicted in a Work;\n iv. rights protecting against unfair competition in regards to a Work,\n     subject to the limitations in paragraph 4(a), below;\n  v. rights protecting the extraction, dissemination, use and reuse of data\n     in a Work;\n vi. database rights (such as those arising under Directive 96/9/EC of the\n     European Parliament and of the Council of 11 March 1996 on the legal\n     protection of databases, and under any national implementation\n     thereof, including any amended or successor version of such\n     directive); and\nvii. other similar, equivalent or corresponding rights throughout the\n     world based on applicable law or treaty, and any national\n     implementations thereof.\n\n2. Waiver. To the greatest extent permitted by, but not in contravention\nof, applicable law, Affirmer hereby overtly, fully, permanently,\nirrevocably and unconditionally waives, abandons, and surrenders all of\nAffirmer\'s Copyright and Related Rights and associated claims and causes\nof action, whether now known or unknown (including existing as well as\nfuture claims and causes of action), in the Work (i) in all territories\nworldwide, (ii) for the maximum duration provided by applicable law or\ntreaty (including future time extensions), (iii) in any current or future\nmedium and for any number of copies, and (iv) for any purpose whatsoever,\nincluding without limitation commercial, advertising or promotional\npurposes (the "Waiver"). Affirmer makes the Waiver for the benefit of each\nmember of the public at large and to the detriment of Affirmer\'s heirs and\nsuccessors, fully intending that such Waiver shall not be subject to\nrevocation, rescission, cancellation, termination, or any other legal or\nequitable action to disrupt the quiet enjoyment of the Work by the public\nas contemplated by Affirmer\'s express Statement of Purpose.\n\n3. Public License Fallback. Should any part of the Waiver for any reason\nbe judged legally invalid or ineffective under applicable law, then the\nWaiver shall be preserved to the maximum extent permitted taking into\naccount Affirmer\'s express Statement of Purpose. In addition, to the\nextent the Waiver is so judged Affirmer hereby grants to each affected\nperson a royalty-free, non transferable, non sublicensable, non exclusive,\nirrevocable and unconditional license to exercise Affirmer\'s Copyright and\nRelated Rights in the Work (i) in all territories worldwide, (ii) for the\nmaximum duration provided by applicable law or treaty (including future\ntime extensions), (iii) in any current or future medium and for any number\nof copies, and (iv) for any purpose whatsoever, including without\nlimitation commercial, advertising or promotional purposes (the\n"License"). The License shall be deemed effective as of the date CC0 was\napplied by Affirmer to the Work. Should any part of the License for any\nreason be judged legally invalid or ineffective under applicable law, such\npartial invalidity or ineffectiveness shall not invalidate the remainder\nof the License, and in such case Affirmer hereby affirms that he or she\nwill not (i) exercise any of his or her remaining Copyright and Related\nRights in the Work or (ii) assert any associated claims and causes of\naction with respect to the Work, in either case contrary to Affirmer\'s\nexpress Statement of Purpose.\n\n4. Limitations and Disclaimers.\n\n a. No trademark or patent rights held by Affirmer are waived, abandoned,\n    surrendered, licensed or otherwise affected by this document.\n b. Affirmer offers the Work as-is and makes no representations or\n    warranties of any kind concerning the Work, express, implied,\n    statutory or otherwise, including without limitation warranties of\n    title, merchantability, fitness for a particular purpose, non\n    infringement, or the absence of latent or other defects, accuracy, or\n    the present or absence of errors, whether or not discoverable, all to\n    the greatest extent permissible under applicable law.\n c. Affirmer disclaims responsibility for clearing rights of other persons\n    that may apply to the Work or any use thereof, including without\n    limitation any person\'s Copyright and Related Rights in the Work.\n    Further, Affirmer disclaims responsibility for obtaining any necessary\n    consents, permissions or other rights required for any use of the\n    Work.\n d. Affirmer understands and acknowledges that Creative Commons is not a\n    party to this document and has no duty or obligation with respect to\n    this CC0 or use of the Work.\n'

_APACHE_2_0_TEXT = 'Apache License\nVersion 2.0, January 2004\nhttp://www.apache.org/licenses/\n\nTERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION\n\n1. Definitions.\n\n"License" shall mean the terms and conditions for use, reproduction, and distribution as defined by Sections 1 through 9 of this document.\n\n"Licensor" shall mean the copyright owner or entity authorized by the copyright owner that is granting the License.\n\n"Legal Entity" shall mean the union of the acting entity and all other entities that control, are controlled by, or are under common control with that entity. For the purposes of this definition, "control" means (i) the power, direct or indirect, to cause the direction or management of such entity, whether by contract or otherwise, or (ii) ownership of fifty percent (50%) or more of the outstanding shares, or (iii) beneficial ownership of such entity.\n\n"You" (or "Your") shall mean an individual or Legal Entity exercising permissions granted by this License.\n\n"Source" form shall mean the preferred form for making modifications, including but not limited to software source code, documentation source, and configuration files.\n\n"Object" form shall mean any form resulting from mechanical transformation or translation of a Source form, including but not limited to compiled object code, generated documentation, and conversions to other media types.\n\n"Work" shall mean the work of authorship, whether in Source or Object form, made available under the License, as indicated by a copyright notice that is included in or attached to the work (an example is provided in the Appendix below).\n\n"Derivative Works" shall mean any work, whether in Source or Object form, that is based on (or derived from) the Work and for which the editorial revisions, annotations, elaborations, or other modifications represent, as a whole, an original work of authorship. For the purposes of this License, Derivative Works shall not include works that remain separable from, or merely link (or bind by name) to the interfaces of, the Work and Derivative Works thereof.\n\n"Contribution" shall mean any work of authorship, including the original version of the Work and any modifications or additions to that Work or Derivative Works thereof, that is intentionally submitted to Licensor for inclusion in the Work by the copyright owner or by an individual or Legal Entity authorized to submit on behalf of the copyright owner. For the purposes of this definition, "submitted" means any form of electronic, verbal, or written communication sent to the Licensor or its representatives, including but not limited to communication on electronic mailing lists, source code control systems, and issue tracking systems that are managed by, or on behalf of, the Licensor for the purpose of discussing and improving the Work, but excluding communication that is conspicuously marked or otherwise designated in writing by the copyright owner as "Not a Contribution."\n\n"Contributor" shall mean Licensor and any individual or Legal Entity on behalf of whom a Contribution has been received by Licensor and subsequently incorporated within the Work.\n\n2. Grant of Copyright License. Subject to the terms and conditions of this License, each Contributor hereby grants to You a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable copyright license to reproduce, prepare Derivative Works of, publicly display, publicly perform, sublicense, and distribute the Work and such Derivative Works in Source or Object form.\n\n3. Grant of Patent License. Subject to the terms and conditions of this License, each Contributor hereby grants to You a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable (except as stated in this section) patent license to make, have made, use, offer to sell, sell, import, and otherwise transfer the Work, where such license applies only to those patent claims licensable by such Contributor that are necessarily infringed by their Contribution(s) alone or by combination of their Contribution(s) with the Work to which such Contribution(s) was submitted. If You institute patent litigation against any entity (including a cross-claim or counterclaim in a lawsuit) alleging that the Work or a Contribution incorporated within the Work constitutes direct or contributory patent infringement, then any patent licenses granted to You under this License for that Work shall terminate as of the date such litigation is filed.\n\n4. Redistribution. You may reproduce and distribute copies of the Work or Derivative Works thereof in any medium, with or without modifications, and in Source or Object form, provided that You meet the following conditions:\n\n     (a) You must give any other recipients of the Work or Derivative Works a copy of this License; and\n\n     (b) You must cause any modified files to carry prominent notices stating that You changed the files; and\n\n     (c) You must retain, in the Source form of any Derivative Works that You distribute, all copyright, patent, trademark, and attribution notices from the Source form of the Work, excluding those notices that do not pertain to any part of the Derivative Works; and\n\n     (d) If the Work includes a "NOTICE" text file as part of its distribution, then any Derivative Works that You distribute must include a readable copy of the attribution notices contained within such NOTICE file, excluding those notices that do not pertain to any part of the Derivative Works, in at least one of the following places: within a NOTICE text file distributed as part of the Derivative Works; within the Source form or documentation, if provided along with the Derivative Works; or, within a display generated by the Derivative Works, if and wherever such third-party notices normally appear. The contents of the NOTICE file are for informational purposes only and do not modify the License. You may add Your own attribution notices within Derivative Works that You distribute, alongside or as an addendum to the NOTICE text from the Work, provided that such additional attribution notices cannot be construed as modifying the License.\n\n     You may add Your own copyright statement to Your modifications and may provide additional or different license terms and conditions for use, reproduction, or distribution of Your modifications, or for any such Derivative Works as a whole, provided Your use, reproduction, and distribution of the Work otherwise complies with the conditions stated in this License.\n\n5. Submission of Contributions. Unless You explicitly state otherwise, any Contribution intentionally submitted for inclusion in the Work by You to the Licensor shall be under the terms and conditions of this License, without any additional terms or conditions. Notwithstanding the above, nothing herein shall supersede or modify the terms of any separate license agreement you may have executed with Licensor regarding such Contributions.\n\n6. Trademarks. This License does not grant permission to use the trade names, trademarks, service marks, or product names of the Licensor, except as required for reasonable and customary use in describing the origin of the Work and reproducing the content of the NOTICE file.\n\n7. Disclaimer of Warranty. Unless required by applicable law or agreed to in writing, Licensor provides the Work (and each Contributor provides its Contributions) on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied, including, without limitation, any warranties or conditions of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A PARTICULAR PURPOSE. You are solely responsible for determining the appropriateness of using or redistributing the Work and assume any risks associated with Your exercise of permissions under this License.\n\n8. Limitation of Liability. In no event and under no legal theory, whether in tort (including negligence), contract, or otherwise, unless required by applicable law (such as deliberate and grossly negligent acts) or agreed to in writing, shall any Contributor be liable to You for damages, including any direct, indirect, special, incidental, or consequential damages of any character arising as a result of this License or out of the use or inability to use the Work (including but not limited to damages for loss of goodwill, work stoppage, computer failure or malfunction, or any and all other commercial damages or losses), even if such Contributor has been advised of the possibility of such damages.\n\n9. Accepting Warranty or Additional Liability. While redistributing the Work or Derivative Works thereof, You may choose to offer, and charge a fee for, acceptance of support, warranty, indemnity, or other liability obligations and/or rights consistent with this License. However, in accepting such obligations, You may act only on Your own behalf and on Your sole responsibility, not on behalf of any other Contributor, and only if You agree to indemnify, defend, and hold each Contributor harmless for any liability incurred by, or claims asserted against, such Contributor by reason of your accepting any such warranty or additional liability.\n\nEND OF TERMS AND CONDITIONS\n\nAPPENDIX: How to apply the Apache License to your work.\n\nTo apply the Apache License to your work, attach the following boilerplate notice, with the fields enclosed by brackets "[]" replaced with your own identifying information. (Don\'t include the brackets!)  The text should be enclosed in the appropriate comment syntax for the file format. We also recommend that a file or class name and description of purpose be included on the same "printed page" as the copyright notice for easier identification within third-party archives.\n\nCopyright [yyyy] [name of copyright owner]\n\nLicensed under the Apache License, Version 2.0 (the "License");\nyou may not use this file except in compliance with the License.\nYou may obtain a copy of the License at\n\nhttp://www.apache.org/licenses/LICENSE-2.0\n\nUnless required by applicable law or agreed to in writing, software\ndistributed under the License is distributed on an "AS IS" BASIS,\nWITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.\nSee the License for the specific language governing permissions and\nlimitations under the License.\n'

_LGPL_3_0_ONLY_TEXT = 'GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n\nCopyright (C) 2007 Free Software Foundation, Inc. <http://fsf.org/>\n\nEveryone is permitted to copy and distribute verbatim copies of this license document, but changing it is not allowed.\n\nThis version of the GNU Lesser General Public License incorporates the terms and conditions of version 3 of the GNU General Public License, supplemented by the additional permissions listed below.\n\n0. Additional Definitions.\n\nAs used herein, "this License" refers to version 3 of the GNU Lesser General Public License, and the "GNU GPL" refers to version 3 of the GNU General Public License.\n\n"The Library" refers to a covered work governed by this License, other than an Application or a Combined Work as defined below.\n\nAn "Application" is any work that makes use of an interface provided by the Library, but which is not otherwise based on the Library. Defining a subclass of a class defined by the Library is deemed a mode of using an interface provided by the Library.\n\nA "Combined Work" is a work produced by combining or linking an Application with the Library.  The particular version of the Library with which the Combined Work was made is also called the "Linked Version".\n\nThe "Minimal Corresponding Source" for a Combined Work means the Corresponding Source for the Combined Work, excluding any source code for portions of the Combined Work that, considered in isolation, are based on the Application, and not on the Linked Version.\n\nThe "Corresponding Application Code" for a Combined Work means the object code and/or source code for the Application, including any data and utility programs needed for reproducing the Combined Work from the Application, but excluding the System Libraries of the Combined Work.\n\n1. Exception to Section 3 of the GNU GPL.\nYou may convey a covered work under sections 3 and 4 of this License without being bound by section 3 of the GNU GPL.\n\n2. Conveying Modified Versions.\nIf you modify a copy of the Library, and, in your modifications, a facility refers to a function or data to be supplied by an Application that uses the facility (other than as an argument passed when the facility is invoked), then you may convey a copy of the modified version:\n\n     a) under this License, provided that you make a good faith effort to ensure that, in the event an Application does not supply the function or data, the facility still operates, and performs whatever part of its purpose remains meaningful, or\n\n     b) under the GNU GPL, with none of the additional permissions of this License applicable to that copy.\n\n3. Object Code Incorporating Material from Library Header Files.\nThe object code form of an Application may incorporate material from a header file that is part of the Library.  You may convey such object code under terms of your choice, provided that, if the incorporated material is not limited to numerical parameters, data structure layouts and accessors, or small macros, inline functions and templates (ten or fewer lines in length), you do both of the following:\n\n     a) Give prominent notice with each copy of the object code that the Library is used in it and that the Library and its use are covered by this License.\n\n     b) Accompany the object code with a copy of the GNU GPL and this license document.\n\n4. Combined Works.\nYou may convey a Combined Work under terms of your choice that, taken together, effectively do not restrict modification of the portions of the Library contained in the Combined Work and reverse engineering for debugging such modifications, if you also do each of the following:\n\n     a) Give prominent notice with each copy of the Combined Work that the Library is used in it and that the Library and its use are covered by this License.\n\n     b) Accompany the Combined Work with a copy of the GNU GPL and this license document.\n\n     c) For a Combined Work that displays copyright notices during execution, include the copyright notice for the Library among these notices, as well as a reference directing the user to the copies of the GNU GPL and this license document.\n\n     d) Do one of the following:\n\n           0) Convey the Minimal Corresponding Source under the terms of this License, and the Corresponding Application Code in a form suitable for, and under terms that permit, the user to recombine or relink the Application with a modified version of the Linked Version to produce a modified Combined Work, in the manner specified by section 6 of the GNU GPL for conveying Corresponding Source.\n\n          1) Use a suitable shared library mechanism for linking with the Library.  A suitable mechanism is one that (a) uses at run time a copy of the Library already present on the user\'s computer system, and (b) will operate properly with a modified version of the Library that is interface-compatible with the Linked Version.\n\n     e) Provide Installation Information, but only if you would otherwise be required to provide such information under section 6 of the GNU GPL, and only to the extent that such information is necessary to install and execute a modified version of the Combined Work produced by recombining or relinking the Application with a modified version of the Linked Version. (If you use option 4d0, the Installation Information must accompany the Minimal Corresponding Source and Corresponding Application Code. If you use option 4d1, you must provide the Installation Information in the manner specified by section 6 of the GNU GPL for conveying Corresponding Source.)\n\n5. Combined Libraries.\nYou may place library facilities that are a work based on the Library side by side in a single library together with other library facilities that are not Applications and are not covered by this License, and convey such a combined library under terms of your choice, if you do both of the following:\n\n     a) Accompany the combined library with a copy of the same work based on the Library, uncombined with any other library facilities, conveyed under the terms of this License.\n\n     b) Give prominent notice with the combined library that part of it is a work based on the Library, and explaining where to find the accompanying uncombined form of the same work.\n\n6. Revised Versions of the GNU Lesser General Public License.\nThe Free Software Foundation may publish revised and/or new versions of the GNU Lesser General Public License from time to time. Such new versions will be similar in spirit to the present version, but may differ in detail to address new problems or concerns.\n\nEach version is given a distinguishing version number. If the Library as you received it specifies that a certain numbered version of the GNU Lesser General Public License "or any later version" applies to it, you have the option of following the terms and conditions either of that published version or of any later version published by the Free Software Foundation. If the Library as you received it does not specify a version number of the GNU Lesser General Public License, you may choose any version of the GNU Lesser General Public License ever published by the Free Software Foundation.\n\nIf the Library as you received it specifies that a proxy can decide whether future versions of the GNU Lesser General Public License shall\napply, that proxy\'s public statement of acceptance of any version is permanent authorization for you to choose that version for the Library.\n\nGNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n\nCopyright © 2007 Free Software Foundation, Inc. <http://fsf.org/>\n\nEveryone is permitted to copy and distribute verbatim copies of this license document, but changing it is not allowed.\n\nPreamble\n\nThe GNU General Public License is a free, copyleft license for software and other kinds of works.\n\nThe licenses for most software and other practical works are designed to take away your freedom to share and change the works. By contrast, the GNU General Public License is intended to guarantee your freedom to share and change all versions of a program--to make sure it remains free software for all its users. We, the Free Software Foundation, use the GNU General Public License for most of our software; it applies also to any other work released this way by its authors. You can apply it to your programs, too.\n\nWhen we speak of free software, we are referring to freedom, not price. Our General Public Licenses are designed to make sure that you have the freedom to distribute copies of free software (and charge for them if you wish), that you receive source code or can get it if you want it, that you can change the software or use pieces of it in new free programs, and that you know you can do these things.\n\nTo protect your rights, we need to prevent others from denying you these rights or asking you to surrender the rights. Therefore, you have certain responsibilities if you distribute copies of the software, or if you modify it: responsibilities to respect the freedom of others.\n\nFor example, if you distribute copies of such a program, whether gratis or for a fee, you must pass on to the recipients the same freedoms that you received. You must make sure that they, too, receive or can get the source code. And you must show them these terms so they know their rights.\n\nDevelopers that use the GNU GPL protect your rights with two steps: (1) assert copyright on the software, and (2) offer you this License giving you legal permission to copy, distribute and/or modify it.\n\nFor the developers\' and authors\' protection, the GPL clearly explains that there is no warranty for this free software. For both users\' and authors\' sake, the GPL requires that modified versions be marked as changed, so that their problems will not be attributed erroneously to authors of previous versions.\n\nSome devices are designed to deny users access to install or run modified versions of the software inside them, although the manufacturer can do so. This is fundamentally incompatible with the aim of protecting users\' freedom to change the software. The systematic pattern of such abuse occurs in the area of products for individuals to use, which is precisely where it is most unacceptable. Therefore, we have designed this version of the GPL to prohibit the practice for those products. If such problems arise substantially in other domains, we stand ready to extend this provision to those domains in future versions of the GPL, as needed to protect the freedom of users.\n\nFinally, every program is threatened constantly by software patents. States should not allow patents to restrict development and use of software on general-purpose computers, but in those that do, we wish to avoid the special danger that patents applied to a free program could make it effectively proprietary. To prevent this, the GPL assures that patents cannot be used to render the program non-free.\n\nThe precise terms and conditions for copying, distribution and modification follow.\n\nTERMS AND CONDITIONS\n\n0. Definitions.\n\n“This License” refers to version 3 of the GNU General Public License.\n\n“Copyright” also means copyright-like laws that apply to other kinds of works, such as semiconductor masks.\n\n“The Program” refers to any copyrightable work licensed under this License. Each licensee is addressed as “you”. “Licensees” and “recipients” may be individuals or organizations.\n\nTo “modify” a work means to copy from or adapt all or part of the work in a fashion requiring copyright permission, other than the making of an exact copy. The resulting work is called a “modified version” of the earlier work or a work “based on” the earlier work.\n\nA “covered work” means either the unmodified Program or a work based on the Program.\n\nTo “propagate” a work means to do anything with it that, without permission, would make you directly or secondarily liable for infringement under applicable copyright law, except executing it on a computer or modifying a private copy. Propagation includes copying, distribution (with or without modification), making available to the public, and in some countries other activities as well.\n\nTo “convey” a work means any kind of propagation that enables other parties to make or receive copies. Mere interaction with a user through a computer network, with no transfer of a copy, is not conveying.\n\nAn interactive user interface displays “Appropriate Legal Notices” to the extent that it includes a convenient and prominently visible feature that (1) displays an appropriate copyright notice, and (2) tells the user that there is no warranty for the work (except to the extent that warranties are provided), that licensees may convey the work under this License, and how to view a copy of this License. If the interface presents a list of user commands or options, such as a menu, a prominent item in the list meets this criterion.\n\n1. Source Code.\nThe “source code” for a work means the preferred form of the work for making modifications to it. “Object code” means any non-source form of a work.\n\nA “Standard Interface” means an interface that either is an official standard defined by a recognized standards body, or, in the case of interfaces specified for a particular programming language, one that is widely used among developers working in that language.\n\nThe “System Libraries” of an executable work include anything, other than the work as a whole, that (a) is included in the normal form of packaging a Major Component, but which is not part of that Major Component, and (b) serves only to enable use of the work with that Major Component, or to implement a Standard Interface for which an implementation is available to the public in source code form. A “Major Component”, in this context, means a major essential component (kernel, window system, and so on) of the specific operating system (if any) on which the executable work runs, or a compiler used to produce the work, or an object code interpreter used to run it.\n\nThe “Corresponding Source” for a work in object code form means all the source code needed to generate, install, and (for an executable work) run the object code and to modify the work, including scripts to control those activities. However, it does not include the work\'s System Libraries, or general-purpose tools or generally available free programs which are used unmodified in performing those activities but which are not part of the work. For example, Corresponding Source includes interface definition files associated with source files for the work, and the source code for shared libraries and dynamically linked subprograms that the work is specifically designed to require, such as by intimate data communication or control flow between those subprograms and other parts of the work.\n\nThe Corresponding Source need not include anything that users can regenerate automatically from other parts of the Corresponding Source.\n\nThe Corresponding Source for a work in source code form is that same work.\n\n2. Basic Permissions.\nAll rights granted under this License are granted for the term of copyright on the Program, and are irrevocable provided the stated conditions are met. This License explicitly affirms your unlimited permission to run the unmodified Program. The output from running a covered work is covered by this License only if the output, given its content, constitutes a covered work. This License acknowledges your rights of fair use or other equivalent, as provided by copyright law.\n\nYou may make, run and propagate covered works that you do not convey, without conditions so long as your license otherwise remains in force. You may convey covered works to others for the sole purpose of having them make modifications exclusively for you, or provide you with facilities for running those works, provided that you comply with the terms of this License in conveying all material for which you do not control copyright. Those thus making or running the covered works for you must do so exclusively on your behalf, under your direction and control, on terms that prohibit them from making any copies of your copyrighted material outside their relationship with you.\n\nConveying under any other circumstances is permitted solely under the conditions stated below. Sublicensing is not allowed; section 10 makes it unnecessary.\n\n3. Protecting Users\' Legal Rights From Anti-Circumvention Law.\nNo covered work shall be deemed part of an effective technological measure under any applicable law fulfilling obligations under article 11 of the WIPO copyright treaty adopted on 20 December 1996, or similar laws prohibiting or restricting circumvention of such measures.\n\nWhen you convey a covered work, you waive any legal power to forbid circumvention of technological measures to the extent such circumvention is effected by exercising rights under this License with respect to the covered work, and you disclaim any intention to limit operation or modification of the work as a means of enforcing, against the work\'s users, your or third parties\' legal rights to forbid circumvention of technological measures.\n\n4. Conveying Verbatim Copies.\nYou may convey verbatim copies of the Program\'s source code as you receive it, in any medium, provided that you conspicuously and appropriately publish on each copy an appropriate copyright notice; keep intact all notices stating that this License and any non-permissive terms added in accord with section 7 apply to the code; keep intact all notices of the absence of any warranty; and give all recipients a copy of this License along with the Program.\n\nYou may charge any price or no price for each copy that you convey, and you may offer support or warranty protection for a fee.\n\n5. Conveying Modified Source Versions.\nYou may convey a work based on the Program, or the modifications to produce it from the Program, in the form of source code under the terms of section 4, provided that you also meet all of these conditions:\n\n     a) The work must carry prominent notices stating that you modified it, and giving a relevant date.\n\n     b) The work must carry prominent notices stating that it is released under this License and any conditions added under section 7. This requirement modifies the requirement in section 4 to “keep intact all notices”.\n\n     c) You must license the entire work, as a whole, under this License to anyone who comes into possession of a copy. This License will therefore apply, along with any applicable section 7 additional terms, to the whole of the work, and all its parts, regardless of how they are packaged. This License gives no permission to license the work in any other way, but it does not invalidate such permission if you have separately received it.\n\n     d) If the work has interactive user interfaces, each must display Appropriate Legal Notices; however, if the Program has interactive interfaces that do not display Appropriate Legal Notices, your work need not make them do so.\n\nA compilation of a covered work with other separate and independent works, which are not by their nature extensions of the covered work, and which are not combined with it such as to form a larger program, in or on a volume of a storage or distribution medium, is called an “aggregate” if the compilation and its resulting copyright are not used to limit the access or legal rights of the compilation\'s users beyond what the individual works permit. Inclusion of a covered work in an aggregate does not cause this License to apply to the other parts of the aggregate.\n\n6. Conveying Non-Source Forms.\nYou may convey a covered work in object code form under the terms of sections 4 and 5, provided that you also convey the machine-readable Corresponding Source under the terms of this License, in one of these ways:\n\n     a) Convey the object code in, or embodied in, a physical product (including a physical distribution medium), accompanied by the Corresponding Source fixed on a durable physical medium customarily used for software interchange.\n\n     b) Convey the object code in, or embodied in, a physical product (including a physical distribution medium), accompanied by a written offer, valid for at least three years and valid for as long as you offer spare parts or customer support for that product model, to give anyone who possesses the object code either (1) a copy of the Corresponding Source for all the software in the product that is covered by this License, on a durable physical medium customarily used for software interchange, for a price no more than your reasonable cost of physically performing this conveying of source, or (2) access to copy the Corresponding Source from a network server at no charge.\n\n     c) Convey individual copies of the object code with a copy of the written offer to provide the Corresponding Source. This alternative is allowed only occasionally and noncommercially, and only if you received the object code with such an offer, in accord with subsection 6b.\n\n     d) Convey the object code by offering access from a designated place (gratis or for a charge), and offer equivalent access to the Corresponding Source in the same way through the same place at no further charge. You need not require recipients to copy the Corresponding Source along with the object code. If the place to copy the object code is a network server, the Corresponding Source may be on a different server (operated by you or a third party) that supports equivalent copying facilities, provided you maintain clear directions next to the object code saying where to find the Corresponding Source. Regardless of what server hosts the Corresponding Source, you remain obligated to ensure that it is available for as long as needed to satisfy these requirements.\n\n     e) Convey the object code using peer-to-peer transmission, provided you inform other peers where the object code and Corresponding Source of the work are being offered to the general public at no charge under subsection 6d.\n\nA separable portion of the object code, whose source code is excluded from the Corresponding Source as a System Library, need not be included in conveying the object code work.\n\nA “User Product” is either (1) a “consumer product”, which means any tangible personal property which is normally used for personal, family, or household purposes, or (2) anything designed or sold for incorporation into a dwelling. In determining whether a product is a consumer product, doubtful cases shall be resolved in favor of coverage. For a particular product received by a particular user, “normally used” refers to a typical or common use of that class of product, regardless of the status of the particular user or of the way in which the particular user actually uses, or expects or is expected to use, the product. A product is a consumer product regardless of whether the product has substantial commercial, industrial or non-consumer uses, unless such uses represent the only significant mode of use of the product.\n\n“Installation Information” for a User Product means any methods, procedures, authorization keys, or other information required to install and execute modified versions of a covered work in that User Product from a modified version of its Corresponding Source. The information must suffice to ensure that the continued functioning of the modified object code is in no case prevented or interfered with solely because modification has been made.\n\nIf you convey an object code work under this section in, or with, or specifically for use in, a User Product, and the conveying occurs as part of a transaction in which the right of possession and use of the User Product is transferred to the recipient in perpetuity or for a fixed term (regardless of how the transaction is characterized), the Corresponding Source conveyed under this section must be accompanied by the Installation Information. But this requirement does not apply if neither you nor any third party retains the ability to install modified object code on the User Product (for example, the work has been installed in ROM).\n\nThe requirement to provide Installation Information does not include a requirement to continue to provide support service, warranty, or updates for a work that has been modified or installed by the recipient, or for the User Product in which it has been modified or installed. Access to a network may be denied when the modification itself materially and adversely affects the operation of the network or violates the rules and protocols for communication across the network.\n\nCorresponding Source conveyed, and Installation Information provided, in accord with this section must be in a format that is publicly documented (and with an implementation available to the public in source code form), and must require no special password or key for unpacking, reading or copying.\n\n7. Additional Terms.\n“Additional permissions” are terms that supplement the terms of this License by making exceptions from one or more of its conditions. Additional permissions that are applicable to the entire Program shall be treated as though they were included in this License, to the extent that they are valid under applicable law. If additional permissions apply only to part of the Program, that part may be used separately under those permissions, but the entire Program remains governed by this License without regard to the additional permissions.\n\nWhen you convey a copy of a covered work, you may at your option remove any additional permissions from that copy, or from any part of it. (Additional permissions may be written to require their own removal in certain cases when you modify the work.) You may place additional permissions on material, added by you to a covered work, for which you have or can give appropriate copyright permission.\n\nNotwithstanding any other provision of this License, for material you add to a covered work, you may (if authorized by the copyright holders of that material) supplement the terms of this License with terms:\n\n     a) Disclaiming warranty or limiting liability differently from the terms of sections 15 and 16 of this License; or\n\n     b) Requiring preservation of specified reasonable legal notices or author attributions in that material or in the Appropriate Legal Notices displayed by works containing it; or\n\n     c) Prohibiting misrepresentation of the origin of that material, or requiring that modified versions of such material be marked in reasonable ways as different from the original version; or\n\n     d) Limiting the use for publicity purposes of names of licensors or authors of the material; or\n\n     e) Declining to grant rights under trademark law for use of some trade names, trademarks, or service marks; or\n\n     f) Requiring indemnification of licensors and authors of that material by anyone who conveys the material (or modified versions of it) with contractual assumptions of liability to the recipient, for any liability that these contractual assumptions directly impose on those licensors and authors.\n\nAll other non-permissive additional terms are considered “further restrictions” within the meaning of section 10. If the Program as you received it, or any part of it, contains a notice stating that it is governed by this License along with a term that is a further restriction, you may remove that term. If a license document contains a further restriction but permits relicensing or conveying under this License, you may add to a covered work material governed by the terms of that license document, provided that the further restriction does not survive such relicensing or conveying.\n\nIf you add terms to a covered work in accord with this section, you must place, in the relevant source files, a statement of the additional terms that apply to those files, or a notice indicating where to find the applicable terms.\n\nAdditional terms, permissive or non-permissive, may be stated in the form of a separately written license, or stated as exceptions; the above requirements apply either way.\n\n8. Termination.\nYou may not propagate or modify a covered work except as expressly provided under this License. Any attempt otherwise to propagate or modify it is void, and will automatically terminate your rights under this License (including any patent licenses granted under the third paragraph of section 11).\n\nHowever, if you cease all violation of this License, then your license from a particular copyright holder is reinstated (a) provisionally, unless and until the copyright holder explicitly and finally terminates your license, and (b) permanently, if the copyright holder fails to notify you of the violation by some reasonable means prior to 60 days after the cessation.\n\nMoreover, your license from a particular copyright holder is reinstated permanently if the copyright holder notifies you of the violation by some reasonable means, this is the first time you have received notice of violation of this License (for any work) from that copyright holder, and you cure the violation prior to 30 days after your receipt of the notice.\n\nTermination of your rights under this section does not terminate the licenses of parties who have received copies or rights from you under this License. If your rights have been terminated and not permanently reinstated, you do not qualify to receive new licenses for the same material under section 10.\n\n9. Acceptance Not Required for Having Copies.\nYou are not required to accept this License in order to receive or run a copy of the Program. Ancillary propagation of a covered work occurring solely as a consequence of using peer-to-peer transmission to receive a copy likewise does not require acceptance. However, nothing other than this License grants you permission to propagate or modify any covered work. These actions infringe copyright if you do not accept this License. Therefore, by modifying or propagating a covered work, you indicate your acceptance of this License to do so.\n\n10. Automatic Licensing of Downstream Recipients.\nEach time you convey a covered work, the recipient automatically receives a license from the original licensors, to run, modify and propagate that work, subject to this License. You are not responsible for enforcing compliance by third parties with this License.\n\nAn “entity transaction” is a transaction transferring control of an organization, or substantially all assets of one, or subdividing an organization, or merging organizations. If propagation of a covered work results from an entity transaction, each party to that transaction who receives a copy of the work also receives whatever licenses to the work the party\'s predecessor in interest had or could give under the previous paragraph, plus a right to possession of the Corresponding Source of the work from the predecessor in interest, if the predecessor has it or can get it with reasonable efforts.\n\nYou may not impose any further restrictions on the exercise of the rights granted or affirmed under this License. For example, you may not impose a license fee, royalty, or other charge for exercise of rights granted under this License, and you may not initiate litigation (including a cross-claim or counterclaim in a lawsuit) alleging that any patent claim is infringed by making, using, selling, offering for sale, or importing the Program or any portion of it.\n\n11. Patents.\nA “contributor” is a copyright holder who authorizes use under this License of the Program or a work on which the Program is based. The work thus licensed is called the contributor\'s “contributor version”.\n\nA contributor\'s “essential patent claims” are all patent claims owned or controlled by the contributor, whether already acquired or hereafter acquired, that would be infringed by some manner, permitted by this License, of making, using, or selling its contributor version, but do not include claims that would be infringed only as a consequence of further modification of the contributor version. For purposes of this definition, “control” includes the right to grant patent sublicenses in a manner consistent with the requirements of this License.\n\nEach contributor grants you a non-exclusive, worldwide, royalty-free patent license under the contributor\'s essential patent claims, to make, use, sell, offer for sale, import and otherwise run, modify and propagate the contents of its contributor version.\n\nIn the following three paragraphs, a “patent license” is any express agreement or commitment, however denominated, not to enforce a patent (such as an express permission to practice a patent or covenant not to sue for patent infringement). To “grant” such a patent license to a party means to make such an agreement or commitment not to enforce a patent against the party.\n\nIf you convey a covered work, knowingly relying on a patent license, and the Corresponding Source of the work is not available for anyone to copy, free of charge and under the terms of this License, through a publicly available network server or other readily accessible means, then you must either (1) cause the Corresponding Source to be so available, or (2) arrange to deprive yourself of the benefit of the patent license for this particular work, or (3) arrange, in a manner consistent with the requirements of this License, to extend the patent license to downstream recipients. “Knowingly relying” means you have actual knowledge that, but for the patent license, your conveying the covered work in a country, or your recipient\'s use of the covered work in a country, would infringe one or more identifiable patents in that country that you have reason to believe are valid.\n\nIf, pursuant to or in connection with a single transaction or arrangement, you convey, or propagate by procuring conveyance of, a covered work, and grant a patent license to some of the parties receiving the covered work authorizing them to use, propagate, modify or convey a specific copy of the covered work, then the patent license you grant is automatically extended to all recipients of the covered work and works based on it.\n\nA patent license is “discriminatory” if it does not include within the scope of its coverage, prohibits the exercise of, or is conditioned on the non-exercise of one or more of the rights that are specifically granted under this License. You may not convey a covered work if you are a party to an arrangement with a third party that is in the business of distributing software, under which you make payment to the third party based on the extent of your activity of conveying the work, and under which the third party grants, to any of the parties who would receive the covered work from you, a discriminatory patent license (a) in connection with copies of the covered work conveyed by you (or copies made from those copies), or (b) primarily for and in connection with specific products or compilations that contain the covered work, unless you entered into that arrangement, or that patent license was granted, prior to 28 March 2007.\n\nNothing in this License shall be construed as excluding or limiting any implied license or other defenses to infringement that may otherwise be available to you under applicable patent law.\n\n12. No Surrender of Others\' Freedom.\nIf conditions are imposed on you (whether by court order, agreement or otherwise) that contradict the conditions of this License, they do not excuse you from the conditions of this License. If you cannot convey a covered work so as to satisfy simultaneously your obligations under this License and any other pertinent obligations, then as a consequence you may not convey it at all. For example, if you agree to terms that obligate you to collect a royalty for further conveying from those to whom you convey the Program, the only way you could satisfy both those terms and this License would be to refrain entirely from conveying the Program.\n\n13. Use with the GNU Affero General Public License.\nNotwithstanding any other provision of this License, you have permission to link or combine any covered work with a work licensed under version 3 of the GNU Affero General Public License into a single combined work, and to convey the resulting work. The terms of this License will continue to apply to the part which is the covered work, but the special requirements of the GNU Affero General Public License, section 13, concerning interaction through a network will apply to the combination as such.\n\n14. Revised Versions of this License.\nThe Free Software Foundation may publish revised and/or new versions of the GNU General Public License from time to time. Such new versions will be similar in spirit to the present version, but may differ in detail to address new problems or concerns.\n\nEach version is given a distinguishing version number. If the Program specifies that a certain numbered version of the GNU General Public License “or any later version” applies to it, you have the option of following the terms and conditions either of that numbered version or of any later version published by the Free Software Foundation. If the Program does not specify a version number of the GNU General Public License, you may choose any version ever published by the Free Software Foundation.\n\nIf the Program specifies that a proxy can decide which future versions of the GNU General Public License can be used, that proxy\'s public statement of acceptance of a version permanently authorizes you to choose that version for the Program.\n\nLater license versions may give you additional or different permissions. However, no additional obligations are imposed on any author or copyright holder as a result of your choosing to follow a later version.\n\n15. Disclaimer of Warranty.\nTHERE IS NO WARRANTY FOR THE PROGRAM, TO THE EXTENT PERMITTED BY APPLICABLE LAW. EXCEPT WHEN OTHERWISE STATED IN WRITING THE COPYRIGHT HOLDERS AND/OR OTHER PARTIES PROVIDE THE PROGRAM “AS IS” WITHOUT WARRANTY OF ANY KIND, EITHER EXPRESSED OR IMPLIED, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE. THE ENTIRE RISK AS TO THE QUALITY AND PERFORMANCE OF THE PROGRAM IS WITH YOU. SHOULD THE PROGRAM PROVE DEFECTIVE, YOU ASSUME THE COST OF ALL NECESSARY SERVICING, REPAIR OR CORRECTION.\n\n16. Limitation of Liability.\nIN NO EVENT UNLESS REQUIRED BY APPLICABLE LAW OR AGREED TO IN WRITING WILL ANY COPYRIGHT HOLDER, OR ANY OTHER PARTY WHO MODIFIES AND/OR CONVEYS THE PROGRAM AS PERMITTED ABOVE, BE LIABLE TO YOU FOR DAMAGES, INCLUDING ANY GENERAL, SPECIAL, INCIDENTAL OR CONSEQUENTIAL DAMAGES ARISING OUT OF THE USE OR INABILITY TO USE THE PROGRAM (INCLUDING BUT NOT LIMITED TO LOSS OF DATA OR DATA BEING RENDERED INACCURATE OR LOSSES SUSTAINED BY YOU OR THIRD PARTIES OR A FAILURE OF THE PROGRAM TO OPERATE WITH ANY OTHER PROGRAMS), EVEN IF SUCH HOLDER OR OTHER PARTY HAS BEEN ADVISED OF THE POSSIBILITY OF SUCH DAMAGES.\n\n17. Interpretation of Sections 15 and 16.\nIf the disclaimer of warranty and limitation of liability provided above cannot be given local legal effect according to their terms, reviewing courts shall apply local law that most closely approximates an absolute waiver of all civil liability in connection with the Program, unless a warranty or assumption of liability accompanies a copy of the Program in return for a fee.\n\nEND OF TERMS AND CONDITIONS\n\nHow to Apply These Terms to Your New Programs\n\nIf you develop a new program, and you want it to be of the greatest possible use to the public, the best way to achieve this is to make it free software which everyone can redistribute and change under these terms.\n\nTo do so, attach the following notices to the program. It is safest to attach them to the start of each source file to most effectively state the exclusion of warranty; and each file should have at least the “copyright” line and a pointer to where the full notice is found.\n\n     <one line to give the program\'s name and a brief idea of what it does.>\n     Copyright (C) <year>  <name of author>\n\n     This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.\n\n     This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more details.\n\n     You should have received a copy of the GNU General Public License along with this program.  If not, see <http://www.gnu.org/licenses/>.\n\nAlso add information on how to contact you by electronic and paper mail.\n\nIf the program does terminal interaction, make it output a short notice like this when it starts in an interactive mode:\n\n     <program>  Copyright (C) <year>  <name of author>\n     This program comes with ABSOLUTELY NO WARRANTY; for details type `show w\'.\n     This is free software, and you are welcome to redistribute it under certain conditions; type `show c\' for details.\n\nThe hypothetical commands `show w\' and `show c\' should show the appropriate parts of the General Public License. Of course, your program\'s commands might be different; for a GUI interface, you would use an “about box”.\n\nYou should also get your employer (if you work as a programmer) or school, if any, to sign a “copyright disclaimer” for the program, if necessary. For more information on this, and how to apply and follow the GNU GPL, see <http://www.gnu.org/licenses/>.\n\nThe GNU General Public License does not permit incorporating your program into proprietary programs. If your program is a subroutine library, you may consider it more useful to permit linking proprietary applications with the library. If this is what you want to do, use the GNU Lesser General Public License instead of this License. But first, please read <http://www.gnu.org/philosophy/why-not-lgpl.html>.\n'

_GPL_3_0_ONLY_TEXT = "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n\nCopyright © 2007 Free Software Foundation, Inc. <https://fsf.org/>\n\nEveryone is permitted to copy and distribute verbatim copies of this license document, but changing it is not allowed.\n\nPreamble\n\nThe GNU General Public License is a free, copyleft license for software and other kinds of works.\n\nThe licenses for most software and other practical works are designed to take away your freedom to share and change the works. By contrast, the GNU General Public License is intended to guarantee your freedom to share and change all versions of a program--to make sure it remains free software for all its users. We, the Free Software Foundation, use the GNU General Public License for most of our software; it applies also to any other work released this way by its authors. You can apply it to your programs, too.\n\nWhen we speak of free software, we are referring to freedom, not price. Our General Public Licenses are designed to make sure that you have the freedom to distribute copies of free software (and charge for them if you wish), that you receive source code or can get it if you want it, that you can change the software or use pieces of it in new free programs, and that you know you can do these things.\n\nTo protect your rights, we need to prevent others from denying you these rights or asking you to surrender the rights. Therefore, you have certain responsibilities if you distribute copies of the software, or if you modify it: responsibilities to respect the freedom of others.\n\nFor example, if you distribute copies of such a program, whether gratis or for a fee, you must pass on to the recipients the same freedoms that you received. You must make sure that they, too, receive or can get the source code. And you must show them these terms so they know their rights.\n\nDevelopers that use the GNU GPL protect your rights with two steps: (1) assert copyright on the software, and (2) offer you this License giving you legal permission to copy, distribute and/or modify it.\n\nFor the developers' and authors' protection, the GPL clearly explains that there is no warranty for this free software. For both users' and authors' sake, the GPL requires that modified versions be marked as changed, so that their problems will not be attributed erroneously to authors of previous versions.\n\nSome devices are designed to deny users access to install or run modified versions of the software inside them, although the manufacturer can do so. This is fundamentally incompatible with the aim of protecting users' freedom to change the software. The systematic pattern of such abuse occurs in the area of products for individuals to use, which is precisely where it is most unacceptable. Therefore, we have designed this version of the GPL to prohibit the practice for those products. If such problems arise substantially in other domains, we stand ready to extend this provision to those domains in future versions of the GPL, as needed to protect the freedom of users.\n\nFinally, every program is threatened constantly by software patents. States should not allow patents to restrict development and use of software on general-purpose computers, but in those that do, we wish to avoid the special danger that patents applied to a free program could make it effectively proprietary. To prevent this, the GPL assures that patents cannot be used to render the program non-free.\n\nThe precise terms and conditions for copying, distribution and modification follow.\n\nTERMS AND CONDITIONS\n\n0. Definitions.\n\n“This License” refers to version 3 of the GNU General Public License.\n\n“Copyright” also means copyright-like laws that apply to other kinds of works, such as semiconductor masks.\n\n“The Program” refers to any copyrightable work licensed under this License. Each licensee is addressed as “you”. “Licensees” and “recipients” may be individuals or organizations.\n\nTo “modify” a work means to copy from or adapt all or part of the work in a fashion requiring copyright permission, other than the making of an exact copy. The resulting work is called a “modified version” of the earlier work or a work “based on” the earlier work.\n\nA “covered work” means either the unmodified Program or a work based on the Program.\n\nTo “propagate” a work means to do anything with it that, without permission, would make you directly or secondarily liable for infringement under applicable copyright law, except executing it on a computer or modifying a private copy. Propagation includes copying, distribution (with or without modification), making available to the public, and in some countries other activities as well.\n\nTo “convey” a work means any kind of propagation that enables other parties to make or receive copies. Mere interaction with a user through a computer network, with no transfer of a copy, is not conveying.\n\nAn interactive user interface displays “Appropriate Legal Notices” to the extent that it includes a convenient and prominently visible feature that (1) displays an appropriate copyright notice, and (2) tells the user that there is no warranty for the work (except to the extent that warranties are provided), that licensees may convey the work under this License, and how to view a copy of this License. If the interface presents a list of user commands or options, such as a menu, a prominent item in the list meets this criterion.\n\n1. Source Code.\nThe “source code” for a work means the preferred form of the work for making modifications to it. “Object code” means any non-source form of a work.\n\nA “Standard Interface” means an interface that either is an official standard defined by a recognized standards body, or, in the case of interfaces specified for a particular programming language, one that is widely used among developers working in that language.\n\nThe “System Libraries” of an executable work include anything, other than the work as a whole, that (a) is included in the normal form of packaging a Major Component, but which is not part of that Major Component, and (b) serves only to enable use of the work with that Major Component, or to implement a Standard Interface for which an implementation is available to the public in source code form. A “Major Component”, in this context, means a major essential component (kernel, window system, and so on) of the specific operating system (if any) on which the executable work runs, or a compiler used to produce the work, or an object code interpreter used to run it.\n\nThe “Corresponding Source” for a work in object code form means all the source code needed to generate, install, and (for an executable work) run the object code and to modify the work, including scripts to control those activities. However, it does not include the work's System Libraries, or general-purpose tools or generally available free programs which are used unmodified in performing those activities but which are not part of the work. For example, Corresponding Source includes interface definition files associated with source files for the work, and the source code for shared libraries and dynamically linked subprograms that the work is specifically designed to require, such as by intimate data communication or control flow between those subprograms and other parts of the work.\n\nThe Corresponding Source need not include anything that users can regenerate automatically from other parts of the Corresponding Source.\n\nThe Corresponding Source for a work in source code form is that same work.\n\n2. Basic Permissions.\nAll rights granted under this License are granted for the term of copyright on the Program, and are irrevocable provided the stated conditions are met. This License explicitly affirms your unlimited permission to run the unmodified Program. The output from running a covered work is covered by this License only if the output, given its content, constitutes a covered work. This License acknowledges your rights of fair use or other equivalent, as provided by copyright law.\n\nYou may make, run and propagate covered works that you do not convey, without conditions so long as your license otherwise remains in force. You may convey covered works to others for the sole purpose of having them make modifications exclusively for you, or provide you with facilities for running those works, provided that you comply with the terms of this License in conveying all material for which you do not control copyright. Those thus making or running the covered works for you must do so exclusively on your behalf, under your direction and control, on terms that prohibit them from making any copies of your copyrighted material outside their relationship with you.\n\nConveying under any other circumstances is permitted solely under the conditions stated below. Sublicensing is not allowed; section 10 makes it unnecessary.\n\n3. Protecting Users' Legal Rights From Anti-Circumvention Law.\nNo covered work shall be deemed part of an effective technological measure under any applicable law fulfilling obligations under article 11 of the WIPO copyright treaty adopted on 20 December 1996, or similar laws prohibiting or restricting circumvention of such measures.\n\nWhen you convey a covered work, you waive any legal power to forbid circumvention of technological measures to the extent such circumvention is effected by exercising rights under this License with respect to the covered work, and you disclaim any intention to limit operation or modification of the work as a means of enforcing, against the work's users, your or third parties' legal rights to forbid circumvention of technological measures.\n\n4. Conveying Verbatim Copies.\nYou may convey verbatim copies of the Program's source code as you receive it, in any medium, provided that you conspicuously and appropriately publish on each copy an appropriate copyright notice; keep intact all notices stating that this License and any non-permissive terms added in accord with section 7 apply to the code; keep intact all notices of the absence of any warranty; and give all recipients a copy of this License along with the Program.\n\nYou may charge any price or no price for each copy that you convey, and you may offer support or warranty protection for a fee.\n\n5. Conveying Modified Source Versions.\nYou may convey a work based on the Program, or the modifications to produce it from the Program, in the form of source code under the terms of section 4, provided that you also meet all of these conditions:\n\n     a) The work must carry prominent notices stating that you modified it, and giving a relevant date.\n\n     b) The work must carry prominent notices stating that it is released under this License and any conditions added under section 7. This requirement modifies the requirement in section 4 to “keep intact all notices”.\n\n     c) You must license the entire work, as a whole, under this License to anyone who comes into possession of a copy. This License will therefore apply, along with any applicable section 7 additional terms, to the whole of the work, and all its parts, regardless of how they are packaged. This License gives no permission to license the work in any other way, but it does not invalidate such permission if you have separately received it.\n\n     d) If the work has interactive user interfaces, each must display Appropriate Legal Notices; however, if the Program has interactive interfaces that do not display Appropriate Legal Notices, your work need not make them do so.\n\nA compilation of a covered work with other separate and independent works, which are not by their nature extensions of the covered work, and which are not combined with it such as to form a larger program, in or on a volume of a storage or distribution medium, is called an “aggregate” if the compilation and its resulting copyright are not used to limit the access or legal rights of the compilation's users beyond what the individual works permit. Inclusion of a covered work in an aggregate does not cause this License to apply to the other parts of the aggregate.\n\n6. Conveying Non-Source Forms.\nYou may convey a covered work in object code form under the terms of sections 4 and 5, provided that you also convey the machine-readable Corresponding Source under the terms of this License, in one of these ways:\n\n     a) Convey the object code in, or embodied in, a physical product (including a physical distribution medium), accompanied by the Corresponding Source fixed on a durable physical medium customarily used for software interchange.\n\n     b) Convey the object code in, or embodied in, a physical product (including a physical distribution medium), accompanied by a written offer, valid for at least three years and valid for as long as you offer spare parts or customer support for that product model, to give anyone who possesses the object code either (1) a copy of the Corresponding Source for all the software in the product that is covered by this License, on a durable physical medium customarily used for software interchange, for a price no more than your reasonable cost of physically performing this conveying of source, or (2) access to copy the Corresponding Source from a network server at no charge.\n\n     c) Convey individual copies of the object code with a copy of the written offer to provide the Corresponding Source. This alternative is allowed only occasionally and noncommercially, and only if you received the object code with such an offer, in accord with subsection 6b.\n\n     d) Convey the object code by offering access from a designated place (gratis or for a charge), and offer equivalent access to the Corresponding Source in the same way through the same place at no further charge. You need not require recipients to copy the Corresponding Source along with the object code. If the place to copy the object code is a network server, the Corresponding Source may be on a different server (operated by you or a third party) that supports equivalent copying facilities, provided you maintain clear directions next to the object code saying where to find the Corresponding Source. Regardless of what server hosts the Corresponding Source, you remain obligated to ensure that it is available for as long as needed to satisfy these requirements.\n\n     e) Convey the object code using peer-to-peer transmission, provided you inform other peers where the object code and Corresponding Source of the work are being offered to the general public at no charge under subsection 6d.\n\nA separable portion of the object code, whose source code is excluded from the Corresponding Source as a System Library, need not be included in conveying the object code work.\n\nA “User Product” is either (1) a “consumer product”, which means any tangible personal property which is normally used for personal, family, or household purposes, or (2) anything designed or sold for incorporation into a dwelling. In determining whether a product is a consumer product, doubtful cases shall be resolved in favor of coverage. For a particular product received by a particular user, “normally used” refers to a typical or common use of that class of product, regardless of the status of the particular user or of the way in which the particular user actually uses, or expects or is expected to use, the product. A product is a consumer product regardless of whether the product has substantial commercial, industrial or non-consumer uses, unless such uses represent the only significant mode of use of the product.\n\n“Installation Information” for a User Product means any methods, procedures, authorization keys, or other information required to install and execute modified versions of a covered work in that User Product from a modified version of its Corresponding Source. The information must suffice to ensure that the continued functioning of the modified object code is in no case prevented or interfered with solely because modification has been made.\n\nIf you convey an object code work under this section in, or with, or specifically for use in, a User Product, and the conveying occurs as part of a transaction in which the right of possession and use of the User Product is transferred to the recipient in perpetuity or for a fixed term (regardless of how the transaction is characterized), the Corresponding Source conveyed under this section must be accompanied by the Installation Information. But this requirement does not apply if neither you nor any third party retains the ability to install modified object code on the User Product (for example, the work has been installed in ROM).\n\nThe requirement to provide Installation Information does not include a requirement to continue to provide support service, warranty, or updates for a work that has been modified or installed by the recipient, or for the User Product in which it has been modified or installed. Access to a network may be denied when the modification itself materially and adversely affects the operation of the network or violates the rules and protocols for communication across the network.\n\nCorresponding Source conveyed, and Installation Information provided, in accord with this section must be in a format that is publicly documented (and with an implementation available to the public in source code form), and must require no special password or key for unpacking, reading or copying.\n\n7. Additional Terms.\n“Additional permissions” are terms that supplement the terms of this License by making exceptions from one or more of its conditions. Additional permissions that are applicable to the entire Program shall be treated as though they were included in this License, to the extent that they are valid under applicable law. If additional permissions apply only to part of the Program, that part may be used separately under those permissions, but the entire Program remains governed by this License without regard to the additional permissions.\n\nWhen you convey a copy of a covered work, you may at your option remove any additional permissions from that copy, or from any part of it. (Additional permissions may be written to require their own removal in certain cases when you modify the work.) You may place additional permissions on material, added by you to a covered work, for which you have or can give appropriate copyright permission.\n\nNotwithstanding any other provision of this License, for material you add to a covered work, you may (if authorized by the copyright holders of that material) supplement the terms of this License with terms:\n\n     a) Disclaiming warranty or limiting liability differently from the terms of sections 15 and 16 of this License; or\n\n     b) Requiring preservation of specified reasonable legal notices or author attributions in that material or in the Appropriate Legal Notices displayed by works containing it; or\n\n     c) Prohibiting misrepresentation of the origin of that material, or requiring that modified versions of such material be marked in reasonable ways as different from the original version; or\n\n     d) Limiting the use for publicity purposes of names of licensors or authors of the material; or\n\n     e) Declining to grant rights under trademark law for use of some trade names, trademarks, or service marks; or\n\n     f) Requiring indemnification of licensors and authors of that material by anyone who conveys the material (or modified versions of it) with contractual assumptions of liability to the recipient, for any liability that these contractual assumptions directly impose on those licensors and authors.\n\nAll other non-permissive additional terms are considered “further restrictions” within the meaning of section 10. If the Program as you received it, or any part of it, contains a notice stating that it is governed by this License along with a term that is a further restriction, you may remove that term. If a license document contains a further restriction but permits relicensing or conveying under this License, you may add to a covered work material governed by the terms of that license document, provided that the further restriction does not survive such relicensing or conveying.\n\nIf you add terms to a covered work in accord with this section, you must place, in the relevant source files, a statement of the additional terms that apply to those files, or a notice indicating where to find the applicable terms.\n\nAdditional terms, permissive or non-permissive, may be stated in the form of a separately written license, or stated as exceptions; the above requirements apply either way.\n\n8. Termination.\nYou may not propagate or modify a covered work except as expressly provided under this License. Any attempt otherwise to propagate or modify it is void, and will automatically terminate your rights under this License (including any patent licenses granted under the third paragraph of section 11).\n\nHowever, if you cease all violation of this License, then your license from a particular copyright holder is reinstated (a) provisionally, unless and until the copyright holder explicitly and finally terminates your license, and (b) permanently, if the copyright holder fails to notify you of the violation by some reasonable means prior to 60 days after the cessation.\n\nMoreover, your license from a particular copyright holder is reinstated permanently if the copyright holder notifies you of the violation by some reasonable means, this is the first time you have received notice of violation of this License (for any work) from that copyright holder, and you cure the violation prior to 30 days after your receipt of the notice.\n\nTermination of your rights under this section does not terminate the licenses of parties who have received copies or rights from you under this License. If your rights have been terminated and not permanently reinstated, you do not qualify to receive new licenses for the same material under section 10.\n\n9. Acceptance Not Required for Having Copies.\nYou are not required to accept this License in order to receive or run a copy of the Program. Ancillary propagation of a covered work occurring solely as a consequence of using peer-to-peer transmission to receive a copy likewise does not require acceptance. However, nothing other than this License grants you permission to propagate or modify any covered work. These actions infringe copyright if you do not accept this License. Therefore, by modifying or propagating a covered work, you indicate your acceptance of this License to do so.\n\n10. Automatic Licensing of Downstream Recipients.\nEach time you convey a covered work, the recipient automatically receives a license from the original licensors, to run, modify and propagate that work, subject to this License. You are not responsible for enforcing compliance by third parties with this License.\n\nAn “entity transaction” is a transaction transferring control of an organization, or substantially all assets of one, or subdividing an organization, or merging organizations. If propagation of a covered work results from an entity transaction, each party to that transaction who receives a copy of the work also receives whatever licenses to the work the party's predecessor in interest had or could give under the previous paragraph, plus a right to possession of the Corresponding Source of the work from the predecessor in interest, if the predecessor has it or can get it with reasonable efforts.\n\nYou may not impose any further restrictions on the exercise of the rights granted or affirmed under this License. For example, you may not impose a license fee, royalty, or other charge for exercise of rights granted under this License, and you may not initiate litigation (including a cross-claim or counterclaim in a lawsuit) alleging that any patent claim is infringed by making, using, selling, offering for sale, or importing the Program or any portion of it.\n\n11. Patents.\nA “contributor” is a copyright holder who authorizes use under this License of the Program or a work on which the Program is based. The work thus licensed is called the contributor's “contributor version”.\n\nA contributor's “essential patent claims” are all patent claims owned or controlled by the contributor, whether already acquired or hereafter acquired, that would be infringed by some manner, permitted by this License, of making, using, or selling its contributor version, but do not include claims that would be infringed only as a consequence of further modification of the contributor version. For purposes of this definition, “control” includes the right to grant patent sublicenses in a manner consistent with the requirements of this License.\n\nEach contributor grants you a non-exclusive, worldwide, royalty-free patent license under the contributor's essential patent claims, to make, use, sell, offer for sale, import and otherwise run, modify and propagate the contents of its contributor version.\n\nIn the following three paragraphs, a “patent license” is any express agreement or commitment, however denominated, not to enforce a patent (such as an express permission to practice a patent or covenant not to sue for patent infringement). To “grant” such a patent license to a party means to make such an agreement or commitment not to enforce a patent against the party.\n\nIf you convey a covered work, knowingly relying on a patent license, and the Corresponding Source of the work is not available for anyone to copy, free of charge and under the terms of this License, through a publicly available network server or other readily accessible means, then you must either (1) cause the Corresponding Source to be so available, or (2) arrange to deprive yourself of the benefit of the patent license for this particular work, or (3) arrange, in a manner consistent with the requirements of this License, to extend the patent license to downstream recipients. “Knowingly relying” means you have actual knowledge that, but for the patent license, your conveying the covered work in a country, or your recipient's use of the covered work in a country, would infringe one or more identifiable patents in that country that you have reason to believe are valid.\n\nIf, pursuant to or in connection with a single transaction or arrangement, you convey, or propagate by procuring conveyance of, a covered work, and grant a patent license to some of the parties receiving the covered work authorizing them to use, propagate, modify or convey a specific copy of the covered work, then the patent license you grant is automatically extended to all recipients of the covered work and works based on it.\n\nA patent license is “discriminatory” if it does not include within the scope of its coverage, prohibits the exercise of, or is conditioned on the non-exercise of one or more of the rights that are specifically granted under this License. You may not convey a covered work if you are a party to an arrangement with a third party that is in the business of distributing software, under which you make payment to the third party based on the extent of your activity of conveying the work, and under which the third party grants, to any of the parties who would receive the covered work from you, a discriminatory patent license (a) in connection with copies of the covered work conveyed by you (or copies made from those copies), or (b) primarily for and in connection with specific products or compilations that contain the covered work, unless you entered into that arrangement, or that patent license was granted, prior to 28 March 2007.\n\nNothing in this License shall be construed as excluding or limiting any implied license or other defenses to infringement that may otherwise be available to you under applicable patent law.\n\n12. No Surrender of Others' Freedom.\nIf conditions are imposed on you (whether by court order, agreement or otherwise) that contradict the conditions of this License, they do not excuse you from the conditions of this License. If you cannot convey a covered work so as to satisfy simultaneously your obligations under this License and any other pertinent obligations, then as a consequence you may not convey it at all. For example, if you agree to terms that obligate you to collect a royalty for further conveying from those to whom you convey the Program, the only way you could satisfy both those terms and this License would be to refrain entirely from conveying the Program.\n\n13. Use with the GNU Affero General Public License.\nNotwithstanding any other provision of this License, you have permission to link or combine any covered work with a work licensed under version 3 of the GNU Affero General Public License into a single combined work, and to convey the resulting work. The terms of this License will continue to apply to the part which is the covered work, but the special requirements of the GNU Affero General Public License, section 13, concerning interaction through a network will apply to the combination as such.\n\n14. Revised Versions of this License.\nThe Free Software Foundation may publish revised and/or new versions of the GNU General Public License from time to time. Such new versions will be similar in spirit to the present version, but may differ in detail to address new problems or concerns.\n\nEach version is given a distinguishing version number. If the Program specifies that a certain numbered version of the GNU General Public License “or any later version” applies to it, you have the option of following the terms and conditions either of that numbered version or of any later version published by the Free Software Foundation. If the Program does not specify a version number of the GNU General Public License, you may choose any version ever published by the Free Software Foundation.\n\nIf the Program specifies that a proxy can decide which future versions of the GNU General Public License can be used, that proxy's public statement of acceptance of a version permanently authorizes you to choose that version for the Program.\n\nLater license versions may give you additional or different permissions. However, no additional obligations are imposed on any author or copyright holder as a result of your choosing to follow a later version.\n\n15. Disclaimer of Warranty.\nTHERE IS NO WARRANTY FOR THE PROGRAM, TO THE EXTENT PERMITTED BY APPLICABLE LAW. EXCEPT WHEN OTHERWISE STATED IN WRITING THE COPYRIGHT HOLDERS AND/OR OTHER PARTIES PROVIDE THE PROGRAM “AS IS” WITHOUT WARRANTY OF ANY KIND, EITHER EXPRESSED OR IMPLIED, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE. THE ENTIRE RISK AS TO THE QUALITY AND PERFORMANCE OF THE PROGRAM IS WITH YOU. SHOULD THE PROGRAM PROVE DEFECTIVE, YOU ASSUME THE COST OF ALL NECESSARY SERVICING, REPAIR OR CORRECTION.\n\n16. Limitation of Liability.\nIN NO EVENT UNLESS REQUIRED BY APPLICABLE LAW OR AGREED TO IN WRITING WILL ANY COPYRIGHT HOLDER, OR ANY OTHER PARTY WHO MODIFIES AND/OR CONVEYS THE PROGRAM AS PERMITTED ABOVE, BE LIABLE TO YOU FOR DAMAGES, INCLUDING ANY GENERAL, SPECIAL, INCIDENTAL OR CONSEQUENTIAL DAMAGES ARISING OUT OF THE USE OR INABILITY TO USE THE PROGRAM (INCLUDING BUT NOT LIMITED TO LOSS OF DATA OR DATA BEING RENDERED INACCURATE OR LOSSES SUSTAINED BY YOU OR THIRD PARTIES OR A FAILURE OF THE PROGRAM TO OPERATE WITH ANY OTHER PROGRAMS), EVEN IF SUCH HOLDER OR OTHER PARTY HAS BEEN ADVISED OF THE POSSIBILITY OF SUCH DAMAGES.\n\n17. Interpretation of Sections 15 and 16.\nIf the disclaimer of warranty and limitation of liability provided above cannot be given local legal effect according to their terms, reviewing courts shall apply local law that most closely approximates an absolute waiver of all civil liability in connection with the Program, unless a warranty or assumption of liability accompanies a copy of the Program in return for a fee.\n\nEND OF TERMS AND CONDITIONS\n\nHow to Apply These Terms to Your New Programs\n\nIf you develop a new program, and you want it to be of the greatest possible use to the public, the best way to achieve this is to make it free software which everyone can redistribute and change under these terms.\n\nTo do so, attach the following notices to the program. It is safest to attach them to the start of each source file to most effectively state the exclusion of warranty; and each file should have at least the “copyright” line and a pointer to where the full notice is found.\n\n     <one line to give the program's name and a brief idea of what it does.>\n     Copyright (C) <year>  <name of author>\n\n     This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.\n\n     This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more details.\n\n     You should have received a copy of the GNU General Public License along with this program.  If not, see <https://www.gnu.org/licenses/>.\n\nAlso add information on how to contact you by electronic and paper mail.\n\nIf the program does terminal interaction, make it output a short notice like this when it starts in an interactive mode:\n\n     <program>  Copyright (C) <year>  <name of author>\n     This program comes with ABSOLUTELY NO WARRANTY; for details type `show w'.\n     This is free software, and you are welcome to redistribute it under certain conditions; type `show c' for details.\n\nThe hypothetical commands `show w' and `show c' should show the appropriate parts of the General Public License. Of course, your program's commands might be different; for a GUI interface, you would use an “about box”.\n\nYou should also get your employer (if you work as a programmer) or school, if any, to sign a “copyright disclaimer” for the program, if necessary. For more information on this, and how to apply and follow the GNU GPL, see <https://www.gnu.org/licenses/>.\n\nThe GNU General Public License does not permit incorporating your program into proprietary programs. If your program is a subroutine library, you may consider it more useful to permit linking proprietary applications with the library. If this is what you want to do, use the GNU Lesser General Public License instead of this License. But first, please read <https://www.gnu.org/philosophy/why-not-lgpl.html>.\n"

_DEFAULT_KOTLIN_VERSIONS = {
    "kotlin_version": "2.4.21",
    "fabric_language_kotlin_version": "1.14.2+kotlin.2.4.21",
    "kotlin_for_neoforge_version": "6.5.0",
    "kotlin_for_forge_version": "6.4.0",
    "kotlin_for_forge_loader_range": "[6,)",
}

_KOTLIN_VERSIONS_BY_MC: dict[str, dict[str, str]] = {
    "26.3": _DEFAULT_KOTLIN_VERSIONS,
}


def _resolve_kotlin_versions(mc_version: str) -> dict[str, str]:
    return dict(_KOTLIN_VERSIONS_BY_MC.get(mc_version.strip(), _DEFAULT_KOTLIN_VERSIONS))


_MOD_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_MAVEN_SEGMENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_MAIN_CLASS_RE = re.compile(r"^[A-Z][A-Za-z0-9_]*$")
_ZEROVER_RE = re.compile(
    r"^0\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_CALVER_TOKEN_RE = re.compile(r"YYYY|0Y|YY|0M|MM|0W|WW|0D|DD|MAJOR|MINOR|MICRO|PATCH")
_CALVER_DATE_TOKEN_RE = re.compile(r"YYYY|0Y|YY|0M|MM|0W|WW|0D|DD")
_CALVER_OUTPUT_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]*$")
_JAVA_TOKEN_RE = re.compile(
    r"//[^\n]*"
    r"|/\*[\s\S]*?\*/"
    r'|"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
)


def normalize_license_id(license_id: str) -> str:
    """Normalize a license identifier or alias to a canonical supported key."""
    key = license_id.strip()
    return _LICENSE_ALIASES.get(key.lower(), key)


def derive_mod_id(mod_name: str) -> str:
    """Derive a valid lowercase Minecraft mod ID from a display name."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", mod_name.strip().lower()).strip("_")
    if not cleaned:
        return ""
    if cleaned[0].isdigit():
        cleaned = f"m_{cleaned}"
    cleaned = cleaned[:64].rstrip("_")
    return cleaned


def derive_main_class(mod_name: str) -> str:
    """Derive a PascalCase Java/Kotlin class prefix from a display name."""
    tokens = [tok for tok in re.split(r"[^A-Za-z0-9]+", mod_name.strip()) if tok]
    if not tokens:
        return ""
    parts = [tok[0].upper() + tok[1:] for tok in tokens]
    candidate = "".join(parts)
    if candidate[0].isdigit():
        candidate = f"Mod{candidate}"
    if candidate in JAVA_KEYWORDS:
        candidate = f"{candidate}Mod"
    return candidate


def parse_authors(authors: str | list[str] | tuple[str, ...]) -> list[str]:
    """Parse a comma-separated author string or sequence into stripped names."""
    if isinstance(authors, str):
        items = authors.split(",")
    else:
        items = list(authors)
    return [item.strip() for item in items if item and item.strip()]


def parse_loaders(loaders: str | list[str] | tuple[str, ...]) -> list[str]:
    """Parse loader names into a deduplicated list ordered by SUPPORTED_LOADERS."""
    if isinstance(loaders, str):
        raw_items = loaders.split(",")
    else:
        raw_items = list(loaders)
    cleaned = [str(item).strip().lower() for item in raw_items if str(item).strip()]
    order_index = {name: idx for idx, name in enumerate(SUPPORTED_LOADERS)}
    deduped: list[str] = []
    seen: set[str] = set()
    for item in cleaned:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    deduped.sort(key=lambda name: (order_index.get(name, len(SUPPORTED_LOADERS)), name))
    return deduped


def validate_loaders(loaders: list[str]) -> str | None:
    """Return an error string if loaders selection is invalid, else None."""
    if not loaders:
        return "At least one Mod Loader must be selected."
    unsupported = [item for item in loaders if item not in SUPPORTED_LOADERS]
    if unsupported:
        return (
            f"Unsupported mod loader(s): {', '.join(unsupported)}. "
            f"Expected a subset of: {', '.join(SUPPORTED_LOADERS)}."
        )
    return None


def detect_available_loaders(files: dict[str, bytes]) -> list[str]:
    """Detect which loader subprojects exist in a template file map."""
    found: set[str] = set()
    for raw_path in files:
        rel = _normalize_rel_path(raw_path)
        for loader in SUPPORTED_LOADERS:
            if rel.startswith(f"{loader}/"):
                found.add(loader)
    return [loader for loader in SUPPORTED_LOADERS if loader in found]


def format_calver(pattern: str, today: datetime.date | None = None) -> str:
    """Format a CalVer pattern according to calver.org tokens."""
    current = today or datetime.date.today()
    iso_week = current.isocalendar().week
    mapping = {
        "YYYY": f"{current.year:04d}",
        "0Y": f"{current.year % 100:02d}",
        "YY": str(current.year % 100),
        "0M": f"{current.month:02d}",
        "MM": str(current.month),
        "0W": f"{iso_week:02d}",
        "WW": str(iso_week),
        "0D": f"{current.day:02d}",
        "DD": str(current.day),
        "MAJOR": "1",
        "MINOR": "1",
        "MICRO": "0",
        "PATCH": "0",
    }
    return _CALVER_TOKEN_RE.sub(lambda m: mapping[m.group(0)], pattern.strip())


def validate_zerover(version: str) -> str | None:
    """Validate a ZeroVer version string (0ver.org: 0.MINOR.MICRO)."""
    if not _ZEROVER_RE.fullmatch(version.strip()):
        return "ZeroVer must start with 0.MINOR.MICRO (e.g. 0.1.0)."
    return None


def validate_semver(version: str) -> str | None:
    """Validate a SemVer 2.0.0 version string (semver.org: MAJOR.MINOR.PATCH)."""
    if not _SEMVER_RE.fullmatch(version.strip()):
        return "SemVer must follow MAJOR.MINOR.PATCH (e.g. 1.0.0)."
    return None


def validate_calver_pattern(pattern: str) -> str | None:
    """Validate a CalVer format pattern (calver.org)."""
    stripped = pattern.strip()
    if not stripped:
        return "CalVer format pattern is required."
    if not _CALVER_DATE_TOKEN_RE.search(stripped):
        return "CalVer format must include a calendar token (e.g. YYYY, YY, 0M, 0D, 0W)."
    rendered = format_calver(stripped)
    if not _CALVER_OUTPUT_RE.fullmatch(rendered):
        return "CalVer format produces invalid version characters."
    return None


def compute_version(
    schema: str,
    custom_version: str = "",
    mc_version: str = "",
    today: datetime.date | None = None,
    calver_format: str = "YYYY.0M.0D",
    initial_version: str = "",
) -> str:
    """Compute the initial mod version for the selected versioning schema."""
    normalized = schema.strip().lower()
    if normalized == "zerover":
        val = initial_version.strip() or "0.1.0"
        err = validate_zerover(val)
        if err:
            raise ValueError(err)
        return val
    if normalized == "semver":
        val = initial_version.strip() or "1.0.0"
        err = validate_semver(val)
        if err:
            raise ValueError(err)
        return val
    if normalized == "calver":
        err = validate_calver_pattern(calver_format)
        if err:
            raise ValueError(err)
        return format_calver(calver_format, today=today)
    if normalized == "custom":
        value = custom_version.strip()
        if not value:
            raise ValueError("Custom version cannot be empty when schema is 'custom'.")
        return value
    raise ValueError(
        f"Unsupported version schema '{schema}'. Expected one of: {', '.join(SUPPORTED_VERSION_SCHEMAS)}."
    )


def validate_mod_name(mod_name: str) -> str | None:
    """Return an error string if mod_name is invalid, else None."""
    stripped = mod_name.strip()
    if not stripped:
        return "Mod Name is required."
    if any(ch in stripped for ch in ("\r", "\n")):
        return "Mod Name must be a single line."
    return None


def validate_mod_id(mod_id: str) -> str | None:
    """Return an error string if mod_id is invalid, else None."""
    if not _MOD_ID_RE.fullmatch(mod_id):
        return (
            "Mod ID must be 2-64 characters, start with a lowercase letter [a-z], "
            "and contain only [a-z0-9_]."
        )
    return None


def validate_maven_group(maven_group: str) -> str | None:
    """Return an error string if maven_group is invalid, else None."""
    segments = maven_group.split(".")
    if len(segments) < 2:
        return "Maven Group must have at least two dot-separated segments (e.g., com.example)."
    for seg in segments:
        if not _MAVEN_SEGMENT_RE.fullmatch(seg):
            return (
                f"Invalid Maven Group segment '{seg}'. Use lowercase letters, digits, "
                "and underscores, starting with [a-z_]."
            )
        if seg in JAVA_KEYWORDS:
            return f"Maven Group segment '{seg}' is a reserved Java keyword."
    return None


def validate_main_class(main_class: str) -> str | None:
    """Return an error string if main_class is invalid, else None."""
    if not _MAIN_CLASS_RE.fullmatch(main_class):
        return (
            "Main Class must start with an uppercase letter [A-Z] and contain only "
            "letters, digits, and underscores."
        )
    if main_class in JAVA_KEYWORDS:
        return f"Main Class '{main_class}' cannot be a reserved Java keyword."
    return None


def validate_authors(authors: list[str]) -> str | None:
    """Return an error string if authors list is empty, else None."""
    if not authors:
        return "At least one Mod Author is required."
    return None


def validate_url(url: str, label: str = "URL") -> str | None:
    """Return an error string if a non-empty URL does not start with http(s)://."""
    stripped = url.strip()
    if not stripped:
        return None
    if not (stripped.startswith("https://") or stripped.startswith("http://")):
        return f"{label} must start with https:// or http://."
    return None


def generate_license_text(
    license_id: str,
    authors: list[str] | str,
    year: int | None = None,
    custom_spdx: str = "",
    custom_text: str = "",
    mod_name: str = "",
) -> tuple[str, str]:
    """Return ``(spdx_id, license_text)`` for the requested license."""
    canonical = normalize_license_id(license_id)
    author_list = parse_authors(authors)
    author_str = ", ".join(author_list) if author_list else "Author"
    resolved_year = year if year is not None else datetime.date.today().year
    display_name = mod_name.strip() or "This project"

    if canonical == "MIT":
        return "MIT", _MIT_TEMPLATE.format(year=resolved_year, authors=author_str)

    if canonical == "CC0-1.0":
        return "CC0-1.0", _CC0_1_0_TEXT.rstrip("\n") + "\n"

    if canonical == "Apache-2.0":
        text = _APACHE_2_0_TEXT.replace("[yyyy]", str(resolved_year)).replace(
            "[name of copyright owner]", author_str
        )
        return "Apache-2.0", text.rstrip("\n") + "\n"

    if canonical == "LGPL-3.0-only":
        header = f"{display_name}\nCopyright (C) {resolved_year} {author_str}\n\n"
        return "LGPL-3.0-only", header + _LGPL_3_0_ONLY_TEXT.rstrip("\n") + "\n"

    if canonical == "GPL-3.0-only":
        header = f"{display_name}\nCopyright (C) {resolved_year} {author_str}\n\n"
        return "GPL-3.0-only", header + _GPL_3_0_ONLY_TEXT.rstrip("\n") + "\n"

    if canonical == "ARR":
        return "All Rights Reserved", _ARR_TEMPLATE.format(
            year=resolved_year, authors=author_str
        )

    if canonical == "Custom":
        spdx = custom_spdx.strip() or "LicenseRef-Custom"
        body = custom_text.strip()
        if not body:
            body = f"Copyright (c) {resolved_year} {author_str}\n\nLicense: {spdx}\n"
        else:
            body = body + "\n"
        return spdx, body

    raise ValueError(
        f"Unsupported license '{license_id}'. Expected one of: {', '.join(SUPPORTED_LICENSES)}."
    )


@dataclass
class TemplateConfig:
    """Configuration values supplied by the user to initialize a mod template."""

    mod_name: str
    mod_id: str
    authors: list[str]
    maven_group: str
    main_class: str = ""
    description: str = ""
    credits: str = ""
    version_schema: str = "zerover"
    custom_version: str = ""
    calver_format: str = "YYYY.0M.0D"
    initial_version: str = ""
    license_id: str = "MIT"
    custom_license_spdx: str = ""
    custom_license_text: str = ""
    homepage: str = ""
    sources: str = ""
    issues: str = ""
    update_json_url: str = ""
    loaders: list[str] = field(default_factory=lambda: list(DEFAULT_LOADERS))
    use_config_builder: bool = False
    use_kotlin: bool = False
    use_kotlin_dsl: bool = False
    exclude_generator_files: bool = True
    year: int | None = None
    today: datetime.date | None = None

    def __post_init__(self) -> None:
        if not self.main_class.strip():
            self.main_class = derive_main_class(self.mod_name) or "ExampleMod"
        self.loaders = parse_loaders(self.loaders)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TemplateConfig:
        """Build a TemplateConfig from a plain dictionary (e.g. JSON from JS/Pyodide)."""
        today_raw = data.get("today")
        parsed_today: datetime.date | None = None
        if isinstance(today_raw, datetime.date):
            parsed_today = today_raw
        elif isinstance(today_raw, str) and today_raw.strip():
            parsed_today = datetime.date.fromisoformat(today_raw.strip())

        year_raw = data.get("year")
        parsed_year = int(year_raw) if year_raw not in (None, "") else None

        loaders_raw = data.get("loaders")
        parsed_loaders = (
            list(DEFAULT_LOADERS)
            if loaders_raw is None
            else parse_loaders(loaders_raw)
        )

        return cls(
            mod_name=str(data.get("mod_name", "")).strip(),
            mod_id=str(data.get("mod_id", "")).strip(),
            authors=parse_authors(data.get("authors", [])),
            maven_group=str(data.get("maven_group", "")).strip(),
            main_class=str(data.get("main_class", "")).strip(),
            description=str(data.get("description", "")),
            credits=str(data.get("credits", "")).strip(),
            version_schema=str(data.get("version_schema", "zerover")).strip().lower(),
            custom_version=str(data.get("custom_version", "")).strip(),
            calver_format=str(data.get("calver_format", "YYYY.0M.0D")).strip() or "YYYY.0M.0D",
            initial_version=str(data.get("initial_version", "")).strip(),
            license_id=normalize_license_id(str(data.get("license_id", "MIT"))),
            custom_license_spdx=str(data.get("custom_license_spdx", "")).strip(),
            custom_license_text=str(data.get("custom_license_text", "")),
            homepage=str(data.get("homepage", "")).strip(),
            sources=str(data.get("sources", "")).strip(),
            issues=str(data.get("issues", "")).strip(),
            update_json_url=str(data.get("update_json_url", "")).strip(),
            loaders=parsed_loaders,
            use_config_builder=bool(data.get("use_config_builder", False)),
            use_kotlin=bool(data.get("use_kotlin", False)),
            use_kotlin_dsl=bool(data.get("use_kotlin_dsl", False)),
            exclude_generator_files=bool(data.get("exclude_generator_files", True)),
            year=parsed_year,
            today=parsed_today,
        )

    def validate(self) -> list[str]:
        """Return a list of validation error messages (empty if valid)."""
        errors: list[str] = []
        for err in (
            validate_mod_name(self.mod_name),
            validate_mod_id(self.mod_id),
            validate_authors(self.authors),
            validate_maven_group(self.maven_group),
            validate_main_class(self.main_class),
            validate_url(self.homepage, "Homepage URL"),
            validate_url(self.sources, "Sources URL"),
            validate_url(self.issues, "Issues URL"),
            validate_url(self.update_json_url, "Update JSON URL"),
            validate_loaders(self.loaders),
        ):
            if err:
                errors.append(err)

        schema = self.version_schema.lower()
        if schema not in SUPPORTED_VERSION_SCHEMAS:
            errors.append(
                f"Version schema must be one of: {', '.join(SUPPORTED_VERSION_SCHEMAS)}."
            )
        elif schema == "custom" and not self.custom_version.strip():
            errors.append("Custom version string is required when schema is 'custom'.")
        elif schema == "calver":
            calver_err = validate_calver_pattern(self.calver_format)
            if calver_err:
                errors.append(calver_err)
        elif schema == "zerover" and self.initial_version.strip():
            zv_err = validate_zerover(self.initial_version)
            if zv_err:
                errors.append(zv_err)
        elif schema == "semver" and self.initial_version.strip():
            sv_err = validate_semver(self.initial_version)
            if sv_err:
                errors.append(sv_err)

        canonical_license = normalize_license_id(self.license_id)
        if canonical_license not in SUPPORTED_LICENSES:
            errors.append(
                f"License must be one of: {', '.join(SUPPORTED_LICENSES)}."
            )
        elif canonical_license == "Custom" and not self.custom_license_spdx.strip():
            errors.append("Custom license SPDX ID is required when license is 'Custom'.")

        return errors


@dataclass
class TransformResult:
    """Result of transforming an in-memory template repository."""

    files: dict[str, bytes]
    renamed_paths: list[tuple[str, str]] = field(default_factory=list)
    removed_paths: list[str] = field(default_factory=list)
    created_paths: list[str] = field(default_factory=list)
    modified_paths: list[str] = field(default_factory=list)
    resolved_version: str = ""
    resolved_license_spdx: str = ""
    minecraft_version: str = ""
    loaders: list[str] = field(default_factory=list)
    use_config_builder: bool = False
    template_metadata: dict[str, str] = field(default_factory=dict)

    def summary_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary of the transformation."""
        return {
            "resolved_version": self.resolved_version,
            "resolved_license_spdx": self.resolved_license_spdx,
            "minecraft_version": self.minecraft_version,
            "loaders": list(self.loaders),
            "use_config_builder": self.use_config_builder,
            "total_files": len(self.files),
            "renamed_paths": [list(pair) for pair in self.renamed_paths],
            "removed_paths": list(self.removed_paths),
            "created_paths": list(self.created_paths),
            "modified_paths": list(self.modified_paths),
            "template_metadata": dict(self.template_metadata),
        }


def _normalize_rel_path(path: str) -> str:
    normalized = path.replace("\\", "/").lstrip("/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _is_generator_path(rel_path: str) -> bool:
    if rel_path in _GENERATOR_EXACT_PATHS:
        return True
    if any(rel_path.startswith(prefix) for prefix in _GENERATOR_PREFIXES):
        return True
    if rel_path.endswith((".pyc", ".pyo")):
        return True
    return False


def _is_binary_content(rel_path: str, data: bytes) -> bool:
    suffix = PurePosixPath(rel_path).suffix.lower()
    if suffix in _BINARY_EXTENSIONS:
        return True
    if b"\x00" in data:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _detect_line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _parse_properties(text: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            props[key.strip()] = val.strip()
    return props


def detect_template_metadata(files: dict[str, bytes]) -> dict[str, str]:
    """Auto-detect existing template identifiers from repository files."""
    normalized = {_normalize_rel_path(k): v for k, v in files.items()}
    meta = {
        "old_mod_id": "examplemod",
        "old_mod_name": "ExampleMod",
        "old_maven_group": "com.example.examplemod",
        "old_main_class": "ExampleMod",
        "minecraft_version": "26.3",
        "old_root_project": "mod-template",
    }

    if "gradle.properties" in normalized:
        try:
            props = _parse_properties(normalized["gradle.properties"].decode("utf-8"))
        except UnicodeDecodeError:
            props = {}
        if props.get("mod_id"):
            meta["old_mod_id"] = props["mod_id"]
        if props.get("mod_name"):
            meta["old_mod_name"] = props["mod_name"]
        if props.get("maven_group"):
            meta["old_maven_group"] = props["maven_group"]
        if props.get("minecraft_version"):
            meta["minecraft_version"] = props["minecraft_version"]

    fabric_json_path = None
    for path in sorted(normalized):
        if path == "fabric.mod.json" or path.endswith("/fabric.mod.json"):
            fabric_json_path = path
            break
    if fabric_json_path:
        try:
            data = json.loads(normalized[fabric_json_path].decode("utf-8"))
            entrypoints = data.get("entrypoints", {})
            main_eps = entrypoints.get("main", []) if isinstance(entrypoints, dict) else []
            if main_eps:
                first = main_eps[0]
                ep_val = first.get("value", "") if isinstance(first, dict) else str(first)
                if "." in ep_val:
                    meta["old_main_class"] = ep_val.rsplit(".", 1)[-1]
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            pass
    else:
        for path in sorted(normalized):
            if re.match(r"^(?:neoforge|forge)/src/main/(?:java|kotlin)/.+\.(?:java|kt)$", path):
                try:
                    src = normalized[path].decode("utf-8")
                    if "@Mod(" in src:
                        m_cls = re.search(r"\b(?:public\s+)?(?:class|object)\s+([A-Za-z_][A-Za-z0-9_]*)", src)
                        if m_cls:
                            meta["old_main_class"] = m_cls.group(1)
                            break
                except UnicodeDecodeError:
                    pass

    for settings_name in ("settings.gradle", "settings.gradle.kts"):
        if settings_name in normalized:
            try:
                settings_text = normalized[settings_name].decode("utf-8")
                m = re.search(
                    r"""rootProject\.name\s*=\s*(['"])([^'"]+)\1""",
                    settings_text,
                )
                if m:
                    meta["old_root_project"] = m.group(2)
            except UnicodeDecodeError:
                pass
            break

    return meta


def _compute_new_path(
    rel_path: str,
    old_mod_id: str,
    new_mod_id: str,
    old_maven_group: str,
    new_maven_group: str,
    old_main_class: str,
    new_main_class: str,
) -> str:
    old_pkg_path = old_maven_group.replace(".", "/")
    new_pkg_path = new_maven_group.replace(".", "/")
    path = rel_path

    # 1. Java/Kotlin source package directory restructuring
    pkg_pattern = re.compile(
        rf"^(?P<prefix>.*/)?src/(?P<sourceset>[^/]+)/(?P<lang>java|kotlin)/{re.escape(old_pkg_path)}/(?P<rest>.*)$",
        re.IGNORECASE,
    )
    m_pkg = pkg_pattern.match(path)
    if m_pkg:
        prefix = m_pkg.group("prefix") or ""
        sourceset = m_pkg.group("sourceset")
        lang = m_pkg.group("lang")
        rest = m_pkg.group("rest")
        path = f"{prefix}src/{sourceset}/{lang}/{new_pkg_path}/{rest}"

    # 2. Entrypoint/main class filenames inside src/.../(java|kotlin)/
    if re.search(r"(^|/)src/[^/]+/(java|kotlin)/", path):
        posix = PurePosixPath(path)
        stem = posix.stem
        suffix = posix.suffix
        if suffix in (".java", ".kt") and old_main_class:
            if stem == old_main_class or re.fullmatch(
                rf"{re.escape(old_main_class)}[A-Z][A-Za-z0-9_]*", stem
            ):
                new_stem = new_main_class + stem[len(old_main_class) :]
                path = str(posix.with_name(new_stem + suffix))

    # 3. Service loader files
    svc_pattern = re.compile(
        rf"^(?P<prefix>.*/)?META-INF/services/{re.escape(old_maven_group)}(?P<rest>\..*)$",
        re.IGNORECASE,
    )
    m_svc = svc_pattern.match(path)
    if m_svc:
        prefix = m_svc.group("prefix") or ""
        path = f"{prefix}META-INF/services/{new_maven_group}{m_svc.group('rest')}"

    # 4. Resource namespaces: assets/<old_mod_id>/... and data/<old_mod_id>/...
    res_pattern = re.compile(
        rf"^(?P<prefix>.*/)?(?P<kind>assets|data)/{re.escape(old_mod_id)}/(?P<rest>.*)$",
        re.IGNORECASE,
    )
    m_res = res_pattern.match(path)
    if m_res:
        prefix = m_res.group("prefix") or ""
        kind = m_res.group("kind").lower()
        path = f"{prefix}{kind}/{new_mod_id}/{m_res.group('rest')}"

    # 5. Basename renames for mixins, access wideners, and mod icon/banner PNGs
    posix = PurePosixPath(path)
    name = posix.name
    new_name = name

    m_mixin = re.fullmatch(
        rf"{re.escape(old_mod_id)}(\.[a-z0-9_-]+)?\.mixins\.json",
        name,
        re.IGNORECASE,
    )
    if m_mixin:
        loader_part = (m_mixin.group(1) or "").lower()
        new_name = f"{new_mod_id}{loader_part}.mixins.json"
    elif re.fullmatch(rf"{re.escape(old_mod_id)}\.accesswidener", name, re.IGNORECASE):
        new_name = f"{new_mod_id}.accesswidener"
    elif re.fullmatch(
        rf"{re.escape(old_mod_id)}(_banner)?\.png", name, re.IGNORECASE
    ):
        banner_part = (
            "_banner" if name.lower().endswith("_banner.png") else ""
        )
        new_name = f"{new_mod_id}{banner_part}.png"

    if new_name != name:
        path = str(posix.with_name(new_name))

    return path


def _escape_properties_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\n", "\\n")


def _transform_gradle_properties(
    text: str,
    config: TemplateConfig,
    resolved_version: str,
    resolved_spdx: str,
) -> str:
    eol = _detect_line_ending(text)
    authors_str = ", ".join(config.authors)
    updates = {
        "mod_version": resolved_version,
        "maven_group": config.maven_group,
        "mod_name": config.mod_name,
        "mod_author": authors_str,
        "mod_id": config.mod_id,
        "license": resolved_spdx,
        "credits": config.credits,
        "display_url": _escape_properties_value(config.homepage),
        "sources_url": _escape_properties_value(config.sources),
        "issue_tracker_url": _escape_properties_value(config.issues),
        "update_json_url": _escape_properties_value(config.update_json_url),
        "description": _escape_properties_value(config.description),
    }
    out_lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("!") or "=" not in raw_line:
            out_lines.append(raw_line)
            continue
        key, _ = raw_line.split("=", 1)
        key_clean = key.strip()
        if key_clean in updates:
            out_lines.append(f"{key_clean}={updates[key_clean]}")
        else:
            out_lines.append(raw_line)
    trailing = eol if text.endswith(("\n", "\r")) else ""
    return eol.join(out_lines) + trailing


def _transform_settings_gradle(text: str, mod_id: str) -> str:
    return re.sub(
        r"""(rootProject\.name\s*=\s*)(['"])[^'"]*\2""",
        rf"\1'{mod_id}'",
        text,
    )


def _rewrite_entrypoint_value(
    value: str,
    old_maven_group: str,
    new_maven_group: str,
    old_main_class: str,
    new_main_class: str,
) -> str:
    if value == old_maven_group or value.startswith(old_maven_group + "."):
        value = new_maven_group + value[len(old_maven_group) :]
    if old_main_class and "." in value:
        pkg, cls_part = value.rsplit(".", 1)
        if cls_part == old_main_class or re.fullmatch(
            rf"{re.escape(old_main_class)}[A-Z][A-Za-z0-9_]*", cls_part
        ):
            cls_part = new_main_class + cls_part[len(old_main_class) :]
            value = f"{pkg}.{cls_part}"
    return value


def _transform_fabric_mod_json(
    text: str,
    config: TemplateConfig,
    old_mod_id: str,
    old_maven_group: str,
    old_main_class: str,
) -> str:
    data = json.loads(text)
    data["authors"] = list(config.authors)

    existing_contact = data.get("contact")
    uses_contact_placeholders = isinstance(existing_contact, dict) and any(
        isinstance(v, str) and "${" in v for v in existing_contact.values()
    )
    if not uses_contact_placeholders:
        contact: dict[str, str] = {}
        if config.homepage:
            contact["homepage"] = config.homepage
        if config.sources:
            contact["sources"] = config.sources
        if config.issues:
            contact["issues"] = config.issues
        if contact:
            data["contact"] = contact
        else:
            data.pop("contact", None)

    entrypoints = data.get("entrypoints")
    if isinstance(entrypoints, dict):
        for key, entries in entrypoints.items():
            if isinstance(entries, list):
                new_entries = []
                for entry in entries:
                    if isinstance(entry, str):
                        new_entries.append(
                            _rewrite_entrypoint_value(
                                entry,
                                old_maven_group,
                                config.maven_group,
                                old_main_class,
                                config.main_class,
                            )
                        )
                    elif isinstance(entry, dict) and isinstance(entry.get("value"), str):
                        updated_entry = dict(entry)
                        updated_entry["value"] = _rewrite_entrypoint_value(
                            entry["value"],
                            old_maven_group,
                            config.maven_group,
                            old_main_class,
                            config.main_class,
                        )
                        new_entries.append(updated_entry)
                    else:
                        new_entries.append(entry)
                entrypoints[key] = new_entries

    if isinstance(data.get("accessWidener"), str):
        aw = data["accessWidener"]
        if aw.lower() == f"{old_mod_id.lower()}.accesswidener":
            data["accessWidener"] = f"{config.mod_id}.accesswidener"

    suggests = data.get("suggests")
    if isinstance(suggests, dict) and suggests.get("another-mod") == "*":
        suggests.pop("another-mod", None)
        if not suggests:
            data.pop("suggests", None)

    return json.dumps(data, indent=4) + "\n"


def _escape_toml_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _transform_mods_toml(text: str, config: TemplateConfig) -> str:
    eol = _detect_line_ending(text)
    uses_property_placeholders = (
        "${issue_tracker_url}" in text or "${display_url}" in text
    )
    out_lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.lstrip()
        if re.match(r"#?\s*issueTrackerURL\s*=", stripped):
            if "${" in stripped:
                out_lines.append(raw_line)
                continue
            if config.issues:
                escaped = _escape_toml_string(config.issues)
                out_lines.append(f'issueTrackerURL = "{escaped}"')
                continue
        if re.match(r"#?\s*displayURL\s*=", stripped):
            if "${" in stripped:
                out_lines.append(raw_line)
                continue
            if config.homepage:
                escaped = _escape_toml_string(config.homepage)
                out_lines.append(f'displayURL = "{escaped}"')
                continue
        if re.match(r"#?\s*updateJSONURL\s*=", stripped):
            if "${" in stripped:
                out_lines.append(raw_line)
                continue
            if config.update_json_url:
                escaped = _escape_toml_string(config.update_json_url)
                out_lines.append(f'updateJSONURL = "{escaped}"')
                continue
        if re.match(r"#?\s*credits\s*=", stripped):
            if uses_property_placeholders:
                out_lines.append(raw_line)
            elif config.credits:
                out_lines.append('credits="${credits}" #optional')
            else:
                out_lines.append('#credits="${credits}" #optional')
            continue
        out_lines.append(raw_line)
    trailing = eol if text.endswith(("\n", "\r")) else ""
    return eol.join(out_lines) + trailing


def _transform_mixins_json(
    text: str,
    old_mod_id: str,
    new_mod_id: str,
    old_maven_group: str,
    new_maven_group: str,
) -> str:
    data = json.loads(text)
    pkg = data.get("package")
    if isinstance(pkg, str):
        if pkg == old_maven_group or pkg.startswith(old_maven_group + "."):
            data["package"] = new_maven_group + pkg[len(old_maven_group) :]
    refmap = data.get("refmap")
    if isinstance(refmap, str) and old_mod_id in refmap:
        data["refmap"] = refmap.replace(old_mod_id, new_mod_id)
    return json.dumps(data, indent=2) + "\n"


def _transform_service_file(text: str, old_maven_group: str, new_maven_group: str) -> str:
    return text.replace(f"{old_maven_group}.", f"{new_maven_group}.")


def _transform_access_file(
    text: str, old_maven_group: str, new_maven_group: str
) -> str:
    old_pkg_path = old_maven_group.replace(".", "/")
    new_pkg_path = new_maven_group.replace(".", "/")
    text = text.replace(f"{old_pkg_path}/", f"{new_pkg_path}/")
    text = text.replace(f"{old_maven_group}.", f"{new_maven_group}.")
    return text


def _escape_java_string(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "")
        .replace("\n", "\\n")
    )


def _transform_jvm_code_segment(
    segment: str,
    old_maven_group: str,
    new_maven_group: str,
    old_main_class: str,
    new_main_class: str,
) -> str:
    pkg_re = re.compile(
        rf"(\bpackage\s+){re.escape(old_maven_group)}((?:\.[A-Za-z0-9_]+)*\s*;?)"
    )
    segment = pkg_re.sub(rf"\1{new_maven_group}\2", segment)

    imp_re = re.compile(
        rf"(\bimport\s+(?:static\s+)?){re.escape(old_maven_group)}((?:\.[A-Za-z0-9_*]+)*\s*;?)"
    )
    segment = imp_re.sub(rf"\1{new_maven_group}\2", segment)

    segment = segment.replace(f"{old_maven_group}.", f"{new_maven_group}.")

    if old_main_class:
        cls_re = re.compile(rf"\b{re.escape(old_main_class)}([A-Z][A-Za-z0-9_]*)?\b")
        segment = cls_re.sub(
            lambda m: new_main_class + (m.group(1) or ""),
            segment,
        )
    return segment


def _transform_jvm_string_literal(
    literal: str,
    old_mod_id: str,
    new_mod_id: str,
    old_mod_name: str,
    new_mod_name: str,
) -> str:
    inner = literal[1:-1]
    escaped_name = _escape_java_string(new_mod_name)
    if inner == old_mod_id:
        return f'"{new_mod_id}"'
    inner = inner.replace(f"Hello to {old_mod_id}", f"Hello to {new_mod_id}")
    inner = re.sub(r"an example mod", escaped_name, inner, flags=re.IGNORECASE)
    if old_mod_name:
        inner = inner.replace(old_mod_name, escaped_name)
    if old_mod_id and old_mod_id != new_mod_id:
        inner = re.sub(rf"\b{re.escape(old_mod_id)}\b", new_mod_id, inner)
    return f'"{inner}"'


def _transform_jvm_source(
    text: str,
    old_mod_id: str,
    new_mod_id: str,
    old_mod_name: str,
    new_mod_name: str,
    old_maven_group: str,
    new_maven_group: str,
    old_main_class: str,
    new_main_class: str,
) -> str:
    parts: list[str] = []
    pos = 0
    for match in _JAVA_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            parts.append(
                _transform_jvm_code_segment(
                    text[pos:start],
                    old_maven_group,
                    new_maven_group,
                    old_main_class,
                    new_main_class,
                )
            )
        token = match.group(0)
        if token.startswith('"'):
            parts.append(
                _transform_jvm_string_literal(
                    token,
                    old_mod_id,
                    new_mod_id,
                    old_mod_name,
                    new_mod_name,
                )
            )
        else:
            parts.append(token)
        pos = end

    if pos < len(text):
        parts.append(
            _transform_jvm_code_segment(
                text[pos:],
                old_maven_group,
                new_maven_group,
                old_main_class,
                new_main_class,
            )
        )
    return "".join(parts)


def _generate_readme(
    config: TemplateConfig,
    mc_version: str,
    resolved_version: str,
    resolved_spdx: str,
) -> str:
    selected_loaders = parse_loaders(config.loaders)
    loader_labels = {"neoforge": "NeoForge", "forge": "Forge", "fabric": "Fabric"}
    loaders_display = ", ".join(loader_labels.get(l, l) for l in selected_loaders)

    lines: list[str] = [f"# {config.mod_name}", ""]
    if config.description.strip():
        lines.extend([config.description.strip(), ""])

    authors_str = ", ".join(config.authors)
    lines.extend(
        [
            "## Details",
            "",
            f"- **Mod ID:** `{config.mod_id}`",
            f"- **Version:** `{resolved_version}`",
            f"- **Minecraft:** `{mc_version}`",
            f"- **Mod Loader(s):** {loaders_display}",
            f"- **Author(s):** {authors_str}",
            f"- **License:** `{resolved_spdx}`",
            "",
        ]
    )

    if config.homepage or config.sources or config.issues:
        lines.append("## Links")
        lines.append("")
        if config.homepage:
            lines.append(f"- **Homepage:** {config.homepage}")
        if config.sources:
            lines.append(f"- **Sources:** {config.sources}")
        if config.issues:
            lines.append(f"- **Issues:** {config.issues}")
        lines.append("")

    if len(selected_loaders) == 1:
        jars_line = "Built jars are placed in `build/libs/`."
    else:
        dirs = [f"`{l}/build/libs/`" for l in selected_loaders]
        if len(dirs) == 2:
            jars_line = f"Built jars are placed in {dirs[0]} and {dirs[1]}."
        else:
            jars_line = f"Built jars are placed in {', '.join(dirs[:-1])}, and {dirs[-1]}."

    lines.extend(
        [
            "## Building",
            "",
            "```bash",
            "./gradlew build",
            "```",
            "",
            jars_line,
            "",
            "## License",
            "",
            f"Licensed under `{resolved_spdx}`. See [LICENSE](LICENSE) for details.",
            "",
        ]
    )
    return "\n".join(lines)


def _record_removed(path: str, removed_paths: list[str]) -> None:
    if path not in removed_paths:
        removed_paths.append(path)


def _record_created(path: str, created_paths: list[str]) -> None:
    if path not in created_paths:
        created_paths.append(path)


def _record_modified(path: str, modified_paths: list[str]) -> None:
    if path not in modified_paths:
        modified_paths.append(path)


def _remove_gradle_properties_keys(text: str, keys: set[str]) -> str:
    eol = _detect_line_ending(text)
    out_lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped and not stripped.startswith(("#", "!")) and "=" in raw_line:
            key = raw_line.split("=", 1)[0].strip()
            if key in keys:
                continue
        out_lines.append(raw_line)
    trailing = eol if text.endswith(("\n", "\r")) else ""
    return eol.join(out_lines) + trailing


def _remove_gradle_properties_sections(text: str, section_prefixes: tuple[str, ...], keys: set[str]) -> str:
    eol = _detect_line_ending(text)
    out_lines: list[str] = []
    skip_section = False
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if any(stripped.startswith(prefix) for prefix in section_prefixes):
            skip_section = True
            continue
        if skip_section:
            if not stripped:
                skip_section = False
                continue
            if stripped.startswith("#"):
                continue
            if "=" in raw_line and raw_line.split("=", 1)[0].strip() in keys:
                continue
            skip_section = False
        if stripped and not stripped.startswith(("#", "!")) and "=" in raw_line:
            key = raw_line.split("=", 1)[0].strip()
            if key in keys:
                continue
        out_lines.append(raw_line)
    # Collapse excessive blank lines
    cleaned: list[str] = []
    for line in out_lines:
        if not line.strip() and cleaned and not cleaned[-1].strip():
            continue
        cleaned.append(line)
    trailing = eol if text.endswith(("\n", "\r")) else ""
    return eol.join(cleaned).rstrip("\r\n") + trailing


def _apply_config_builder_toggle(
    output_files: dict[str, bytes],
    config: TemplateConfig,
    removed_paths: list[str],
    modified_paths: list[str],
) -> None:
    if config.use_config_builder:
        return

    pkg_path = config.maven_group.replace(".", "/")
    mod_config_path = f"common/src/main/java/{pkg_path}/config/ModConfig.java"
    if mod_config_path in output_files:
        output_files.pop(mod_config_path)
        _record_removed(mod_config_path, removed_paths)

    common_cls_path = f"common/src/main/java/{pkg_path}/CommonClass.java"
    if common_cls_path in output_files:
        text = output_files[common_cls_path].decode("utf-8")
        eol = _detect_line_ending(text)
        text = re.sub(
            rf"^import\s+{re.escape(config.maven_group)}\.config\.ModConfig;\r?\n",
            "",
            text,
            flags=re.MULTILINE,
        )
        text = re.sub(
            r"^import\s+io\.github\.xorberto\.configbuilder\.ConfigBuilder;\r?\n",
            "",
            text,
            flags=re.MULTILINE,
        )
        text = re.sub(
            r"^[ \t]*public static ModConfig CONFIG;\r?\n",
            "",
            text,
            flags=re.MULTILINE,
        )
        text = re.sub(
            r"[ \t]*CONFIG\s*=\s*ConfigBuilder\.builder\(ModConfig::new\)[\s\S]*?\.build\(\);\r?\n"
            r"[ \t]*Constants\.LOG\.info\(\"Loaded config[^\n]*\);\r?\n\r?\n?",
            "",
            text,
        )
        output_files[common_cls_path] = text.encode("utf-8")
        _record_modified(common_cls_path, modified_paths)

    if "gradle.properties" in output_files:
        gp_text = output_files["gradle.properties"].decode("utf-8")
        gp_text = _remove_gradle_properties_keys(
            gp_text, {"enable_configbuilder", "configbuilder_version"}
        )
        output_files["gradle.properties"] = gp_text.encode("utf-8")
        _record_modified("gradle.properties", modified_paths)


def _prune_multiloader_files(
    output_files: dict[str, bytes],
    selected_loaders: list[str],
    modified_paths: list[str],
) -> None:
    has_fabric = "fabric" in selected_loaders
    has_neoforge = "neoforge" in selected_loaders
    has_forge = "forge" in selected_loaders

    # 1. settings.gradle
    if "settings.gradle" in output_files:
        text = output_files["settings.gradle"].decode("utf-8")
        if not has_fabric:
            text = re.sub(
                r"\s*exclusiveContent\s*\{\s*forRepository\s*\{\s*maven\s*\{[^}]*'Fabric'[^}]*\}\s*\}\s*filter\s*\{[^}]*\}\s*\}",
                "",
                text,
                flags=re.DOTALL,
            )
        if not has_forge:
            text = re.sub(
                r"\s*maven\s*\{\s*name\s*=\s*'Forge'[^}]*\}",
                "",
                text,
                flags=re.DOTALL,
            )
        for loader in SUPPORTED_LOADERS:
            if loader not in selected_loaders:
                text = re.sub(
                    rf"^\s*include\(\s*['\"]{loader}['\"]\s*\)\r?\n?",
                    "",
                    text,
                    flags=re.MULTILINE,
                )
        output_files["settings.gradle"] = (text.rstrip() + "\n").encode("utf-8")
        _record_modified("settings.gradle", modified_paths)

    # 2. Root build.gradle
    if "build.gradle" in output_files:
        text = output_files["build.gradle"].decode("utf-8")
        if not has_fabric:
            text = re.sub(
                r"^[ \t]*//[^\n]*fabric-loom[^\n]*\r?\n", "", text, flags=re.MULTILINE | re.IGNORECASE
            )
            text = re.sub(
                r"^[ \t]*id\s+['\"]net\.fabricmc\.fabric-loom['\"][^\n]*\r?\n",
                "",
                text,
                flags=re.MULTILINE,
            )
            for key in ("fabric_version", "fabric_api_version", "fabric_loader_version"):
                text = re.sub(
                    rf"^[ \t]*'{key}'\s*:[^\n]*\r?\n", "", text, flags=re.MULTILINE
                )
        if not has_neoforge:
            for key in ("neoforge_version", "neoforge_loader_version_range"):
                text = re.sub(
                    rf"^[ \t]*'{key}'\s*:[^\n]*\r?\n", "", text, flags=re.MULTILINE
                )
        if not has_forge:
            text = re.sub(
                r"^[ \t]*//[^\n]*minecraftforge[^\n]*\r?\n", "", text, flags=re.MULTILINE | re.IGNORECASE
            )
            text = re.sub(
                r"^[ \t]*id\s+['\"]net\.minecraftforge\.gradle['\"][^\n]*\r?\n",
                "",
                text,
                flags=re.MULTILINE,
            )
            for key in ("forge_version", "forge_loader_version_range"):
                text = re.sub(
                    rf"^[ \t]*'{key}'\s*:[^\n]*\r?\n", "", text, flags=re.MULTILINE
                )
        output_files["build.gradle"] = text.encode("utf-8")
        _record_modified("build.gradle", modified_paths)

    # 3. gradle.properties
    if "gradle.properties" in output_files:
        gp_text = output_files["gradle.properties"].decode("utf-8")
        if not has_fabric:
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# Fabric",),
                {"import_fabric_api", "fabric_api_version", "fabric_loader_version"},
            )
        if not has_neoforge:
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# NeoForge",),
                {"neoforge_version", "neoforge_loader_version_range"},
            )
        if not has_forge:
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# Forge",),
                {"forge_version", "forge_loader_version_range"},
            )
        output_files["gradle.properties"] = gp_text.encode("utf-8")
        _record_modified("gradle.properties", modified_paths)

    # 4. .github/workflows/release.yml
    rel_path = ".github/workflows/release.yml"
    if rel_path in output_files:
        rel_text = output_files[rel_path].decode("utf-8")
        loader_list = " ".join(selected_loaders)
        rel_text = re.sub(
            r"for loader in [^;]+;",
            f"for loader in {loader_list};",
            rel_text,
        )
        rel_text = re.sub(
            r"No release jars found in [^\"]+",
            "No release jars found in " + ", ".join(f"{l}/build/libs" for l in selected_loaders),
            rel_text,
        )
        output_files[rel_path] = rel_text.encode("utf-8")
        _record_modified(rel_path, modified_paths)


def _generate_single_loader_java_entrypoint(
    loader: str,
    config: TemplateConfig,
) -> str:
    pkg = config.maven_group
    main_cls = config.main_class
    cb_imports = (
        f"import {pkg}.config.ModConfig;\n"
        "import io.github.xorberto.configbuilder.ConfigBuilder;\n"
        if config.use_config_builder
        else ""
    )
    cb_field = "    public static ModConfig CONFIG;\n\n" if config.use_config_builder else ""

    if loader == "fabric":
        cb_init = (
            '        CONFIG = ConfigBuilder.builder(ModConfig::new)\n'
            '                .path(FabricLoader.getInstance().getConfigDir().resolve(Constants.MOD_ID + ".properties"))\n'
            "                .build();\n"
            '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get());\n\n'
            if config.use_config_builder
            else ""
        )
        return (
            f"package {pkg};\n\n"
            f"{cb_imports}"
            "import net.fabricmc.api.ModInitializer;\n"
            "import net.fabricmc.loader.api.FabricLoader;\n"
            "import net.minecraft.core.registries.BuiltInRegistries;\n"
            "import net.minecraft.world.item.Items;\n\n"
            f"public class {main_cls} implements ModInitializer {{\n"
            f"{cb_field}"
            "    @Override\n"
            "    public void onInitialize() {\n"
            f"{cb_init}"
            '        String env = FabricLoader.getInstance().isDevelopmentEnvironment() ? "development" : "production";\n'
            '        Constants.LOG.info("Hello from {} on Fabric ({})!", Constants.MOD_NAME, env);\n'
            '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND));\n\n'
            '        if (FabricLoader.getInstance().isModLoaded(Constants.MOD_ID)) {\n'
            f'            Constants.LOG.info("Hello to {{}}", Constants.MOD_ID);\n'
            "        }\n"
            "    }\n"
            "}\n"
        )

    if loader == "neoforge":
        cb_init = (
            '        CONFIG = ConfigBuilder.builder(ModConfig::new)\n'
            '                .path(FMLPaths.CONFIGDIR.get().resolve(Constants.MOD_ID + ".properties"))\n'
            "                .build();\n"
            '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get());\n\n'
            if config.use_config_builder
            else ""
        )
        return (
            f"package {pkg};\n\n"
            f"{cb_imports}"
            "import net.minecraft.core.registries.BuiltInRegistries;\n"
            "import net.minecraft.world.item.Items;\n"
            "import net.neoforged.bus.api.IEventBus;\n"
            "import net.neoforged.fml.ModList;\n"
            "import net.neoforged.fml.common.Mod;\n"
            "import net.neoforged.fml.loading.FMLLoader;\n"
            "import net.neoforged.fml.loading.FMLPaths;\n\n"
            "@Mod(Constants.MOD_ID)\n"
            f"public class {main_cls} {{\n"
            f"{cb_field}"
            f"    public {main_cls}(IEventBus eventBus) {{\n"
            f"{cb_init}"
            '        String env = !FMLLoader.getCurrent().isProduction() ? "development" : "production";\n'
            '        Constants.LOG.info("Hello from {} on NeoForge ({})!", Constants.MOD_NAME, env);\n'
            '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND));\n\n'
            "        if (ModList.get().isLoaded(Constants.MOD_ID)) {\n"
            '            Constants.LOG.info("Hello to {}", Constants.MOD_ID);\n'
            "        }\n"
            "    }\n"
            "}\n"
        )

    # forge
    cb_init = (
        '        CONFIG = ConfigBuilder.builder(ModConfig::new)\n'
        '                .path(FMLPaths.CONFIGDIR.get().resolve(Constants.MOD_ID + ".properties"))\n'
        "                .build();\n"
        '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get());\n\n'
        if config.use_config_builder
        else ""
    )
    return (
        f"package {pkg};\n\n"
        f"{cb_imports}"
        "import net.minecraft.core.registries.BuiltInRegistries;\n"
        "import net.minecraft.world.item.Items;\n"
        "import net.minecraftforge.fml.ModList;\n"
        "import net.minecraftforge.fml.common.Mod;\n"
        "import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;\n"
        "import net.minecraftforge.fml.loading.FMLLoader;\n"
        "import net.minecraftforge.fml.loading.FMLPaths;\n\n"
        "@Mod(Constants.MOD_ID)\n"
        f"public class {main_cls} {{\n"
        f"{cb_field}"
        f"    public {main_cls}(FMLJavaModLoadingContext context) {{\n"
        f"{cb_init}"
        '        String env = !FMLLoader.isProduction() ? "development" : "production";\n'
        '        Constants.LOG.info("Hello from {} on Forge ({})!", Constants.MOD_NAME, env);\n'
        '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND));\n\n'
        "        if (ModList.isLoaded(Constants.MOD_ID)) {\n"
        '            Constants.LOG.info("Hello to {}", Constants.MOD_ID);\n'
        "        }\n"
        "    }\n"
        "}\n"
    )


def _flatten_single_loader(
    output_files: dict[str, bytes],
    loader: str,
    config: TemplateConfig,
    renamed_paths: list[tuple[str, str]],
    removed_paths: list[str],
    created_paths: list[str],
    modified_paths: list[str],
) -> None:
    pkg_path = config.maven_group.replace(".", "/")
    mod_id = config.mod_id
    main_cls = config.main_class

    # 1. Move/merge sources & resources into root src/main/
    moves: list[tuple[str, str]] = [
        (f"common/src/main/java/{pkg_path}/Constants.java", f"src/main/java/{pkg_path}/Constants.java"),
        (f"common/src/main/java/{pkg_path}/mixin/MixinMinecraft.java", f"src/main/java/{pkg_path}/mixin/MixinMinecraft.java"),
        (f"{loader}/src/main/java/{pkg_path}/mixin/MixinTitleScreen.java", f"src/main/java/{pkg_path}/mixin/MixinTitleScreen.java"),
        ("common/src/main/resources/pack.mcmeta", "src/main/resources/pack.mcmeta"),
    ]
    if config.use_config_builder:
        moves.append(
            (f"common/src/main/java/{pkg_path}/config/ModConfig.java", f"src/main/java/{pkg_path}/config/ModConfig.java")
        )

    for src_p, dst_p in moves:
        if src_p in output_files:
            content = output_files.pop(src_p)
            if dst_p.endswith("MixinMinecraft.java"):
                txt = content.decode("utf-8").replace("common mixin!", "mixin!")
                content = txt.encode("utf-8")
            output_files[dst_p] = content
            _record_created(dst_p, created_paths)

    # Copy any assets/ or data/ resources from common or loader into root
    for prefix in ("common/src/main/resources/", f"{loader}/src/main/resources/"):
        for path in sorted(list(output_files.keys())):
            if path.startswith(prefix) and (
                path.startswith(f"{prefix}assets/") or path.startswith(f"{prefix}data/")
            ):
                dst_p = "src/main/resources/" + path[len(prefix):]
                output_files[dst_p] = output_files.pop(path)
                _record_created(dst_p, created_paths)

    # 2. Merge common + loader mixins json into src/main/resources/<mod_id>.mixins.json
    common_mixin_path = f"common/src/main/resources/{mod_id}.mixins.json"
    loader_mixin_path = f"{loader}/src/main/resources/{mod_id}.{loader}.mixins.json"
    merged_mixin: dict[str, Any] | None = None
    if common_mixin_path in output_files:
        merged_mixin = json.loads(output_files.pop(common_mixin_path).decode("utf-8"))
    if loader_mixin_path in output_files:
        loader_mixin = json.loads(output_files.pop(loader_mixin_path).decode("utf-8"))
        if merged_mixin is None:
            merged_mixin = loader_mixin
        else:
            for section in ("mixins", "client", "server"):
                base_list = list(merged_mixin.get(section, []))
                for item in loader_mixin.get(section, []):
                    if item not in base_list:
                        base_list.append(item)
                merged_mixin[section] = base_list
    if merged_mixin is not None:
        root_mixin_path = f"src/main/resources/{mod_id}.mixins.json"
        output_files[root_mixin_path] = (json.dumps(merged_mixin, indent=2) + "\n").encode("utf-8")
        _record_created(root_mixin_path, created_paths)

    # 3. Move & clean up loader descriptor
    if loader == "fabric":
        src_desc = "fabric/src/main/resources/fabric.mod.json"
        if src_desc in output_files:
            data = json.loads(output_files.pop(src_desc).decode("utf-8"))
            if isinstance(data.get("mixins"), list):
                data["mixins"] = [m for m in data["mixins"] if m == f"${{mod_id}}.mixins.json" or m == f"{mod_id}.mixins.json"]
                if not data["mixins"]:
                    data["mixins"] = ["${mod_id}.mixins.json"]
            dst_desc = "src/main/resources/fabric.mod.json"
            output_files[dst_desc] = (json.dumps(data, indent=4) + "\n").encode("utf-8")
            _record_created(dst_desc, created_paths)
    elif loader == "neoforge":
        src_desc = "neoforge/src/main/resources/META-INF/neoforge.mods.toml"
        if src_desc in output_files:
            toml_text = output_files.pop(src_desc).decode("utf-8")
            toml_text = re.sub(
                r"\r?\n?\[\[mixins\]\]\r?\nconfig\s*=\s*\"[^\"]*\.neoforge\.mixins\.json\"\r?\n?",
                "\n",
                toml_text,
            )
            dst_desc = "src/main/resources/META-INF/neoforge.mods.toml"
            output_files[dst_desc] = toml_text.encode("utf-8")
            _record_created(dst_desc, created_paths)
    elif loader == "forge":
        src_desc = "forge/src/main/resources/META-INF/mods.toml"
        if src_desc in output_files:
            dst_desc = "src/main/resources/META-INF/mods.toml"
            output_files[dst_desc] = output_files.pop(src_desc)
            _record_created(dst_desc, created_paths)

    # 4. Generate standalone entrypoint class
    entry_path = f"src/main/java/{pkg_path}/{main_cls}.java"
    output_files[entry_path] = _generate_single_loader_java_entrypoint(loader, config).encode("utf-8")
    _record_created(entry_path, created_paths)

    # 5. Extract plugin versions from root build.gradle & settings.gradle before rewriting
    root_bg_txt = output_files.get("build.gradle", b"").decode("utf-8", errors="replace")
    settings_txt = output_files.get("settings.gradle", b"").decode("utf-8", errors="replace")
    foojay_ver = _extract_groovy_plugin_version(
        settings_txt, "org.gradle.toolchains.foojay-resolver-convention", "1.0.0"
    )
    loom_ver = _extract_groovy_plugin_version(root_bg_txt, "net.fabricmc.fabric-loom", "1.18.1")
    moddev_ver = _extract_groovy_plugin_version(root_bg_txt, "net.neoforged.moddev", "2.0.147")
    fg_ver = _extract_groovy_plugin_version(root_bg_txt, "net.minecraftforge.gradle", "7.0.41")
    shadow_ver = _extract_groovy_plugin_version(root_bg_txt, "com.gradleup.shadow", "9.6.1")
    mod_plugin_ver = _extract_groovy_plugin_version(root_bg_txt, "io.github.xorberto.mod", "1.0.0")

    # 6. Remove all remaining files under common/ and <loader>/
    for path in sorted(list(output_files.keys())):
        if path.startswith("common/") or path.startswith(f"{loader}/"):
            output_files.pop(path)
            _record_removed(path, removed_paths)
    renamed_paths[:] = [
        pair for pair in renamed_paths
        if not (pair[1].startswith("common/") or pair[1].startswith(f"{loader}/"))
    ]

    # 7. Rewrite root settings.gradle
    extra_repo = ""
    if loader == "fabric":
        extra_repo = (
            "        exclusiveContent {\n"
            "            forRepository {\n"
            "                maven {\n"
            "                    name = 'Fabric'\n"
            "                    url = uri('https://maven.fabricmc.net')\n"
            "                }\n"
            "            }\n"
            "            filter {\n"
            "                includeGroupAndSubgroups('net.fabricmc')\n"
            "            }\n"
            "        }\n"
        )
    elif loader == "forge":
        extra_repo = (
            "        maven {\n"
            "            name = 'Forge'\n"
            "            url = uri('https://maven.minecraftforge.net')\n"
            "        }\n"
        )
    output_files["settings.gradle"] = (
        "pluginManagement {\n"
        "    repositories {\n"
        "        gradlePluginPortal()\n"
        "        mavenCentral()\n"
        "        maven {\n"
        "            name = 'GitHubPackages'\n"
        "            url = uri('https://maven.pkg.github.com/xorberto/mod-gradle-scripts')\n"
        "            credentials {\n"
        "                username = providers.gradleProperty('gpr.user')\n"
        "                        .orElse(providers.environmentVariable('GITHUB_ACTOR'))\n"
        "                        .orNull\n"
        "                password = providers.gradleProperty('gpr.key')\n"
        "                        .orElse(providers.environmentVariable('GITHUB_TOKEN'))\n"
        "                        .orNull\n"
        "            }\n"
        "            content {\n"
        "                includeGroupAndSubgroups('io.github.xorberto')\n"
        "            }\n"
        "        }\n"
        f"{extra_repo}"
        "    }\n"
        "}\n\n"
        "plugins {\n"
        f"    id 'org.gradle.toolchains.foojay-resolver-convention' version '{foojay_ver}'\n"
        "}\n\n"
        f"rootProject.name = '{mod_id}'\n"
    ).encode("utf-8")
    _record_modified("settings.gradle", modified_paths)

    # 8. Rewrite root gradle.properties
    if "gradle.properties" in output_files:
        gp_text = output_files["gradle.properties"].decode("utf-8")
        eol = _detect_line_ending(gp_text)
        remove_keys = {"neo_form_version", "included_projects"}
        if not config.use_config_builder:
            remove_keys.update({"use_shadow", "enable_configbuilder", "configbuilder_version"})
        if loader != "fabric":
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# Fabric",),
                {"import_fabric_api", "fabric_api_version", "fabric_loader_version"},
            )
        if loader != "neoforge":
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# NeoForge",),
                {"neoforge_version", "neoforge_loader_version_range"},
            )
        if loader != "forge":
            gp_text = _remove_gradle_properties_sections(
                gp_text,
                ("# Forge",),
                {"forge_version", "forge_loader_version_range"},
            )
        gp_text = _remove_gradle_properties_keys(gp_text, remove_keys)
        # Remove neoform comment lines if present
        gp_lines = [
            line for line in gp_text.splitlines()
            if "neoform" not in line.lower() and "'common' project" not in line.lower()
        ]
        # Replace "# Multi-loader & Libraries" heading if present
        gp_lines = [
            "# Libraries" if line.strip() == "# Multi-loader & Libraries" else line
            for line in gp_lines
        ]
        # Insert mod_loader=<loader> (and use_mixins=true for forge) right after java_version=
        final_lines: list[str] = []
        inserted_loader = False
        for line in gp_lines:
            final_lines.append(line)
            if not inserted_loader and line.strip().startswith("java_version="):
                final_lines.append(f"mod_loader={loader}")
                if loader == "forge":
                    final_lines.append("use_mixins=true")
                inserted_loader = True
        if not inserted_loader:
            final_lines.append(f"mod_loader={loader}")
            if loader == "forge":
                final_lines.append("use_mixins=true")
        gp_out = eol.join(final_lines).rstrip("\r\n") + eol
        output_files["gradle.properties"] = gp_out.encode("utf-8")
        _record_modified("gradle.properties", modified_paths)

    # 9. Rewrite root build.gradle
    shadow_decl = f"    id 'com.gradleup.shadow' version '{shadow_ver}'\n" if config.use_config_builder else ""
    if loader == "fabric":
        loader_plugin = f"    id 'net.fabricmc.fabric-loom' version '{loom_ver}'\n"
        loader_expand = (
            "            'fabric_version'                : fabric_api_version,\n"
            "            'fabric_api_version'            : fabric_api_version,\n"
            "            'fabric_loader_version'         : fabric_loader_version,\n"
        )
        extra_block = ""
        files_matching_block = (
            "        filesMatching(['pack.mcmeta', 'fabric.mod.json', '*.mixins.json']) {\n"
            "            expand jsonExpandProps\n"
            "        }\n\n"
            "        inputs.properties(expandProps)\n\n"
            "        doLast {\n"
            '            def fabricModJson = file("${destinationDir}/fabric.mod.json")\n'
            "            if (fabricModJson.exists()) {\n"
            "                def json = new groovy.json.JsonSlurper().parse(fabricModJson)\n"
            "                if (json.contact instanceof Map) {\n"
            "                    json.contact.values().removeIf { it instanceof String && it.trim().isEmpty() }\n"
            "                    if (json.contact.isEmpty()) {\n"
            "                        json.remove('contact')\n"
            "                    }\n"
            "                }\n"
            "                fabricModJson.setText(groovy.json.JsonOutput.prettyPrint(groovy.json.JsonOutput.toJson(json)) + '\\n', 'UTF-8')\n"
            "            }\n"
            "        }\n"
        )
    elif loader == "neoforge":
        loader_plugin = f"    id 'net.neoforged.moddev' version '{moddev_ver}'\n"
        loader_expand = (
            "            'neoforge_version'              : neoforge_version,\n"
            "            'neoforge_loader_version_range' : neoforge_loader_version_range,\n"
        )
        extra_block = (
            "\nString modId = mod_id\n\n"
            "neoForge {\n"
            "    runs {\n"
            "        data {\n"
            "            clientData()\n"
            "            gameDirectory = file('run/data')\n"
            "            programArguments.addAll([\n"
            "                '--mod', modId,\n"
            "                '--all',\n"
            "                '--output', file('src/generated/resources/').absolutePath,\n"
            "                '--existing', file('src/main/resources/').absolutePath\n"
            "            ])\n"
            "        }\n"
            "    }\n"
            "}\n\n"
            "sourceSets.main.resources { srcDir 'src/generated/resources' }\n"
        )
        files_matching_block = (
            "        filesMatching(['META-INF/neoforge.mods.toml']) {\n"
            "            expand expandProps\n"
            "            filter { String line ->\n"
            '                line ==~ /^\\s*[A-Za-z0-9_]+\\s*=\\s*"\\s*"(\\s*#.*)?$/ ? null : line\n'
            "            }\n"
            "        }\n\n"
            "        filesMatching(['pack.mcmeta', '*.mixins.json']) {\n"
            "            expand jsonExpandProps\n"
            "        }\n\n"
            "        inputs.properties(expandProps)\n"
        )
    else:  # forge
        loader_plugin = f"    id 'net.minecraftforge.gradle' version '{fg_ver}'\n"
        loader_expand = (
            "            'forge_version'                 : forge_version,\n"
            "            'forge_loader_version_range'    : forge_loader_version_range,\n"
        )
        extra_block = ""
        files_matching_block = (
            "        filesMatching(['META-INF/mods.toml']) {\n"
            "            expand expandProps\n"
            "            filter { String line ->\n"
            '                line ==~ /^\\s*[A-Za-z0-9_]+\\s*=\\s*"\\s*"(\\s*#.*)?$/ ? null : line\n'
            "            }\n"
            "        }\n\n"
            "        filesMatching(['pack.mcmeta', '*.mixins.json']) {\n"
            "            expand jsonExpandProps\n"
            "        }\n\n"
            "        inputs.properties(expandProps)\n"
        )

    output_files["build.gradle"] = (
        "plugins {\n"
        f"{loader_plugin}"
        f"{shadow_decl}"
        f"    id 'io.github.xorberto.mod' version '{mod_plugin_ver}'\n"
        "}\n"
        f"{extra_block}\n"
        "afterEvaluate {\n"
        "    tasks.withType(ProcessResources).configureEach {\n"
        "        var expandProps = [\n"
        "            'version'                       : project.version,\n"
        "            'group'                         : project.group,\n"
        "            'minecraft_version'             : minecraft_version,\n"
        "            'minecraft_version_range'       : minecraft_version_range,\n"
        f"{loader_expand}"
        "            'mod_name'                      : mod_name,\n"
        "            'mod_author'                    : mod_author,\n"
        "            'mod_id'                        : mod_id,\n"
        "            'license'                       : license,\n"
        "            'description'                   : project.description,\n"
        "            'credits'                       : credits,\n"
        "            'display_url'                   : display_url,\n"
        "            'sources_url'                   : sources_url,\n"
        "            'issue_tracker_url'             : issue_tracker_url,\n"
        "            'update_json_url'               : update_json_url,\n"
        "            'java_version'                  : java_version\n"
        "        ]\n\n"
        "        var jsonExpandProps = expandProps.collectEntries {\n"
        "            key, value -> [(key): value instanceof String ? value.replace('\\n', '\\\\\\\\n') : value]\n"
        "        }\n\n"
        f"{files_matching_block}"
        "    }\n"
        "}\n"
    ).encode("utf-8")
    _record_modified("build.gradle", modified_paths)

    # 10. Update .github/workflows/release.yml
    rel_path = ".github/workflows/release.yml"
    if rel_path in output_files:
        rel_text = output_files[rel_path].decode("utf-8")
        loader_title = {"fabric": "Fabric", "neoforge": "NeoForge", "forge": "Forge"}[loader]
        rel_text = re.sub(
            r"      - name: Collect [^\n]+\n        shell: bash\n        run: \|[\s\S]*?          ls -lh release-artifacts/\n",
            (
                f"      - name: Collect {loader_title} release jars\n"
                "        shell: bash\n"
                "        run: |\n"
                "          mkdir -p release-artifacts\n"
                "          shopt -s nullglob\n"
                "          for jar in build/libs/*.jar; do\n"
                '            case "$jar" in\n'
                "              *-dev.jar|*-shadow-dev.jar|*-sources.jar|*-javadoc.jar)\n"
                "                continue\n"
                "                ;;\n"
                "            esac\n"
                '            cp "$jar" release-artifacts/\n'
                "          done\n\n"
                "          jars=(release-artifacts/*.jar)\n"
                "          if [[ ${#jars[@]} -eq 0 ]]; then\n"
                '            echo "::error::No release jars found in build/libs"\n'
                "            exit 1\n"
                "          fi\n"
                "          ls -lh release-artifacts/\n"
            ),
            rel_text,
        )
        output_files[rel_path] = rel_text.encode("utf-8")
        _record_modified(rel_path, modified_paths)


def _apply_loader_selection(
    output_files: dict[str, bytes],
    config: TemplateConfig,
    renamed_paths: list[tuple[str, str]],
    removed_paths: list[str],
    created_paths: list[str],
    modified_paths: list[str],
) -> None:
    selected = parse_loaders(config.loaders)
    if len(selected) == 1:
        _flatten_single_loader(
            output_files,
            selected[0],
            config,
            renamed_paths,
            removed_paths,
            created_paths,
            modified_paths,
        )
    else:
        _prune_multiloader_files(output_files, selected, modified_paths)


def _generate_single_loader_kotlin_entrypoint(
    loader: str,
    config: TemplateConfig,
) -> str:
    pkg = config.maven_group
    main_cls = config.main_class
    cb_imports = (
        f"import {pkg}.config.ModConfig\n"
        "import io.github.xorberto.configbuilder.ConfigBuilder\n"
        if config.use_config_builder
        else ""
    )
    cb_prop = "    lateinit var CONFIG: ModConfig\n\n" if config.use_config_builder else ""

    if loader == "fabric":
        cb_init = (
            "        CONFIG = ConfigBuilder.builder(::ModConfig)\n"
            '            .path(FabricLoader.getInstance().configDir.resolve("${Constants.MOD_ID}.properties"))\n'
            "            .build()\n"
            '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get())\n\n'
            if config.use_config_builder
            else ""
        )
        return (
            f"package {pkg}\n\n"
            f"{cb_imports}"
            "import net.fabricmc.api.ModInitializer\n"
            "import net.fabricmc.loader.api.FabricLoader\n"
            "import net.minecraft.core.registries.BuiltInRegistries\n"
            "import net.minecraft.world.item.Items\n\n"
            f"object {main_cls} : ModInitializer {{\n"
            f"{cb_prop}"
            "    override fun onInitialize() {\n"
            f"{cb_init}"
            '        val env = if (FabricLoader.getInstance().isDevelopmentEnvironment) "development" else "production"\n'
            '        Constants.LOG.info("Hello from {} on Fabric ({})!", Constants.MOD_NAME, env)\n'
            '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND))\n\n'
            "        if (FabricLoader.getInstance().isModLoaded(Constants.MOD_ID)) {\n"
            '            Constants.LOG.info("Hello to {}", Constants.MOD_ID)\n'
            "        }\n"
            "    }\n"
            "}\n"
        )

    if loader == "neoforge":
        cb_init = (
            "        CONFIG = ConfigBuilder.builder(::ModConfig)\n"
            '            .path(FMLPaths.CONFIGDIR.get().resolve("${Constants.MOD_ID}.properties"))\n'
            "            .build()\n"
            '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get())\n\n'
            if config.use_config_builder
            else ""
        )
        return (
            f"package {pkg}\n\n"
            f"{cb_imports}"
            "import net.minecraft.core.registries.BuiltInRegistries\n"
            "import net.minecraft.world.item.Items\n"
            "import net.neoforged.fml.ModList\n"
            "import net.neoforged.fml.common.Mod\n"
            "import net.neoforged.fml.loading.FMLLoader\n"
            "import net.neoforged.fml.loading.FMLPaths\n\n"
            "@Mod(Constants.MOD_ID)\n"
            f"object {main_cls} {{\n"
            f"{cb_prop}"
            "    init {\n"
            f"{cb_init}"
            '        val env = if (!FMLLoader.getCurrent().isProduction) "development" else "production"\n'
            '        Constants.LOG.info("Hello from {} on NeoForge ({})!", Constants.MOD_NAME, env)\n'
            '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND))\n\n'
            "        if (ModList.get().isLoaded(Constants.MOD_ID)) {\n"
            '            Constants.LOG.info("Hello to {}", Constants.MOD_ID)\n'
            "        }\n"
            "    }\n"
            "}\n"
        )

    # forge
    cb_init = (
        "        CONFIG = ConfigBuilder.builder(::ModConfig)\n"
        '            .path(FMLPaths.CONFIGDIR.get().resolve("${Constants.MOD_ID}.properties"))\n'
        "            .build()\n"
        '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get())\n\n'
        if config.use_config_builder
        else ""
    )
    return (
        f"package {pkg}\n\n"
        f"{cb_imports}"
        "import net.minecraft.core.registries.BuiltInRegistries\n"
        "import net.minecraft.world.item.Items\n"
        "import net.minecraftforge.fml.ModList\n"
        "import net.minecraftforge.fml.common.Mod\n"
        "import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext\n"
        "import net.minecraftforge.fml.loading.FMLLoader\n"
        "import net.minecraftforge.fml.loading.FMLPaths\n\n"
        "@Mod(Constants.MOD_ID)\n"
        f"class {main_cls}(context: FMLJavaModLoadingContext) {{\n"
        "    init {\n"
        f"{cb_init}"
        '        val env = if (!FMLLoader.isProduction()) "development" else "production"\n'
        '        Constants.LOG.info("Hello from {} on Forge ({})!", Constants.MOD_NAME, env)\n'
        '        Constants.LOG.info("The ID for diamonds is {}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND))\n\n'
        "        if (ModList.isLoaded(Constants.MOD_ID)) {\n"
        '            Constants.LOG.info("Hello to {}", Constants.MOD_ID)\n'
        "        }\n"
        "    }\n"
        f"{cb_prop}"
        "}\n"
    )


def _apply_kotlin_language(
    output_files: dict[str, bytes],
    config: TemplateConfig,
    mc_version: str,
    removed_paths: list[str],
    created_paths: list[str],
    modified_paths: list[str],
) -> None:
    """Convert starter Java classes, Gradle configs, and metadata to Kotlin."""
    kvers = _resolve_kotlin_versions(mc_version)
    selected_loaders = parse_loaders(config.loaders)
    is_single = len(selected_loaders) == 1
    pkg = config.maven_group
    pkg_path = pkg.replace(".", "/")
    main_cls = config.main_class

    has_fabric = "fabric" in selected_loaders
    has_neoforge = "neoforge" in selected_loaders
    has_forge = "forge" in selected_loaders

    # 1. gradle.properties
    if "gradle.properties" in output_files:
        gp_text = output_files["gradle.properties"].decode("utf-8")
        eol = _detect_line_ending(gp_text)
        if "enable_kotlin=" not in gp_text:
            kotlin_lines = [
                f"{eol}# Kotlin",
                "enable_kotlin=true",
                f"kotlin_version={kvers['kotlin_version']}",
            ]
            if has_fabric:
                kotlin_lines.append(
                    f"fabric_language_kotlin_version={kvers['fabric_language_kotlin_version']}"
                )
            if has_neoforge:
                kotlin_lines.append(
                    f"kotlin_for_neoforge_version={kvers['kotlin_for_neoforge_version']}"
                )
            if has_forge:
                kotlin_lines.append(
                    f"kotlin_for_forge_version={kvers['kotlin_for_forge_version']}"
                )
            if has_neoforge or has_forge:
                kotlin_lines.append(
                    f"kotlin_for_forge_loader_range={kvers['kotlin_for_forge_loader_range']}"
                )
            kotlin_block = eol.join(kotlin_lines) + eol
            gp_text = gp_text.rstrip("\r\n") + eol + kotlin_block
            output_files["gradle.properties"] = gp_text.encode("utf-8")
            _record_modified("gradle.properties", modified_paths)

    # 2. Root build.gradle
    if "build.gradle" in output_files:
        bg_text = output_files["build.gradle"].decode("utf-8")
        eol = _detect_line_ending(bg_text)
        if "org.jetbrains.kotlin.jvm" not in bg_text:
            if is_single:
                bg_text = re.sub(
                    r"([ \t]*id\s+['\"]io\.github\.xorberto\.mod['\"][^\n]*)",
                    f"    id 'org.jetbrains.kotlin.jvm' version '{kvers['kotlin_version']}'{eol}\\1",
                    bg_text,
                    count=1,
                )
            else:
                bg_text = re.sub(
                    r"(plugins\s*\{)",
                    rf"\1{eol}    id 'org.jetbrains.kotlin.jvm' version '{kvers['kotlin_version']}' apply false",
                    bg_text,
                    count=1,
                )
        indent = "            " if is_single else "                "
        expand_additions: list[str] = []
        if has_fabric and "fabric_language_kotlin_version" not in bg_text:
            expand_additions.append(
                f"{indent}'fabric_language_kotlin_version' : fabric_language_kotlin_version"
            )
        if has_neoforge and "kotlin_for_neoforge_version" not in bg_text:
            expand_additions.append(
                f"{indent}'kotlin_for_neoforge_version'    : kotlin_for_neoforge_version"
            )
        if has_forge and "kotlin_for_forge_version" not in bg_text:
            expand_additions.append(
                f"{indent}'kotlin_for_forge_version'       : kotlin_for_forge_version"
            )
        if (has_neoforge or has_forge) and "kotlin_for_forge_loader_range" not in bg_text:
            expand_additions.append(
                f"{indent}'kotlin_for_forge_loader_range'  : kotlin_for_forge_loader_range"
            )
        if expand_additions:
            joined = f",{eol}".join(expand_additions)
            bg_text = re.sub(
                r"(\s*'java_version'\s*:\s*java_version)",
                rf"\1,{eol}{joined}",
                bg_text,
                count=1,
            )
        output_files["build.gradle"] = bg_text.encode("utf-8")
        _record_modified("build.gradle", modified_paths)

    # 3. Subproject build.gradle files (multi-loader only)
    if not is_single:
        for sub_bg in ("common/build.gradle", "fabric/build.gradle", "neoforge/build.gradle", "forge/build.gradle"):
            if sub_bg in output_files:
                sub_text = output_files[sub_bg].decode("utf-8")
                eol = _detect_line_ending(sub_text)
                if "org.jetbrains.kotlin.jvm" not in sub_text:
                    sub_text = re.sub(
                        r"([ \t]*id\s+['\"]io\.github\.xorberto\.mod['\"])",
                        f"    id 'org.jetbrains.kotlin.jvm'{eol}\\1",
                        sub_text,
                        count=1,
                    )
                    output_files[sub_bg] = sub_text.encode("utf-8")
                    _record_modified(sub_bg, modified_paths)

    # 4. fabric.mod.json
    fmod_path = "src/main/resources/fabric.mod.json" if is_single else "fabric/src/main/resources/fabric.mod.json"
    if fmod_path in output_files:
        data = json.loads(output_files[fmod_path].decode("utf-8"))
        entrypoints = data.get("entrypoints")
        if isinstance(entrypoints, dict) and isinstance(entrypoints.get("main"), list):
            new_main = []
            for ep in entrypoints["main"]:
                val = ep.get("value", "") if isinstance(ep, dict) else str(ep)
                new_main.append({"adapter": "kotlin", "value": val})
            entrypoints["main"] = new_main
        depends = data.get("depends")
        if isinstance(depends, dict):
            depends["fabric-language-kotlin"] = ">=${fabric_language_kotlin_version}"
        output_files[fmod_path] = (json.dumps(data, indent=4) + "\n").encode("utf-8")
        _record_modified(fmod_path, modified_paths)

    # 5. neoforge.mods.toml
    nf_toml_path = (
        "src/main/resources/META-INF/neoforge.mods.toml"
        if is_single and selected_loaders[0] == "neoforge"
        else "neoforge/src/main/resources/META-INF/neoforge.mods.toml"
    )
    if nf_toml_path in output_files:
        toml_text = output_files[nf_toml_path].decode("utf-8")
        eol = _detect_line_ending(toml_text)
        toml_text = re.sub(r'modLoader\s*=\s*"javafml"', 'modLoader = "kotlinforforge"', toml_text)
        toml_text = re.sub(
            r'loaderVersion\s*=\s*"\$\{neoforge_loader_version_range\}"',
            'loaderVersion = "${kotlin_for_forge_loader_range}"',
            toml_text,
        )
        if 'modId = "kotlinforforge"' not in toml_text:
            kff_dep = (
                f"[[dependencies.${{mod_id}}]]{eol}"
                f'modId = "kotlinforforge"{eol}'
                f'type="required"{eol}'
                f'versionRange = "[${{kotlin_for_neoforge_version}},)"{eol}'
                f'ordering = "NONE"{eol}'
                f'side = "BOTH"{eol}{eol}'
            )
            toml_text = re.sub(
                r"(\[\[dependencies\.\$\{mod_id\}\]\])",
                kff_dep + r"\1",
                toml_text,
                count=1,
            )
        output_files[nf_toml_path] = toml_text.encode("utf-8")
        _record_modified(nf_toml_path, modified_paths)

    # 6. forge mods.toml
    fg_toml_path = (
        "src/main/resources/META-INF/mods.toml"
        if is_single and selected_loaders[0] == "forge"
        else "forge/src/main/resources/META-INF/mods.toml"
    )
    if fg_toml_path in output_files:
        toml_text = output_files[fg_toml_path].decode("utf-8")
        eol = _detect_line_ending(toml_text)
        toml_text = re.sub(r'modLoader\s*=\s*"javafml"', 'modLoader = "kotlinforforge"', toml_text)
        toml_text = re.sub(
            r'loaderVersion\s*=\s*"\$\{forge_loader_version_range\}"',
            'loaderVersion = "${kotlin_for_forge_loader_range}"',
            toml_text,
        )
        if 'modId = "kotlinforforge"' not in toml_text:
            kff_dep = (
                f"[[dependencies.${{mod_id}}]]{eol}"
                f'modId = "kotlinforforge"{eol}'
                f'mandatory = true{eol}'
                f'versionRange = "[${{kotlin_for_forge_version}},)"{eol}'
                f'ordering = "NONE"{eol}'
                f'side = "BOTH"{eol}{eol}'
            )
            toml_text = re.sub(
                r"(\[\[dependencies\.\$\{mod_id\}\]\])",
                kff_dep + r"\1",
                toml_text,
                count=1,
            )
        output_files[fg_toml_path] = toml_text.encode("utf-8")
        _record_modified(fg_toml_path, modified_paths)

    # 7. Replace starter Java classes with Kotlin (keep Mixins in Java)
    escaped_name = _escape_java_string(config.mod_name)
    prefix = "" if is_single else "common/"
    kotlin_sources: dict[tuple[str, str], str] = {
        (
            f"{prefix}src/main/java/{pkg_path}/Constants.java",
            f"{prefix}src/main/kotlin/{pkg_path}/Constants.kt",
        ): (
            f"package {pkg}\n\n"
            f"import org.slf4j.Logger\n"
            f"import org.slf4j.LoggerFactory\n\n"
            f"object Constants {{\n"
            f'    const val MOD_ID = "{config.mod_id}"\n'
            f'    const val MOD_NAME = "{escaped_name}"\n'
            f"    @JvmField\n"
            f"    val LOG: Logger = LoggerFactory.getLogger(MOD_NAME)\n"
            f"}}\n"
        ),
    }

    if config.use_config_builder:
        kotlin_sources[
            (
                f"{prefix}src/main/java/{pkg_path}/config/ModConfig.java",
                f"{prefix}src/main/kotlin/{pkg_path}/config/ModConfig.kt",
            )
        ] = (
            f"package {pkg}.config\n\n"
            f"import io.github.xorberto.configbuilder.ConfigBuilder\n"
            f"import io.github.xorberto.configbuilder.entry.ConfigEntry\n\n"
            f"class ModConfig(builder: ConfigBuilder) {{\n"
            f"    val enabled: ConfigEntry<Boolean>\n"
            f"    val exampleValue: ConfigEntry<Int>\n\n"
            f"    init {{\n"
            f'        builder.header("{escaped_name} configuration")\n'
            f'        this.enabled = builder.booleanEntry("enabled", true).comment("Whether {escaped_name} features are enabled")\n'
            f'        this.exampleValue = builder.integerEntry("example_value", 10, 0, 100).comment("An example integer value between 0 and 100")\n'
            f"    }}\n"
            f"}}\n"
        )

    if is_single:
        loader = selected_loaders[0]
        kotlin_sources[
            (
                f"src/main/java/{pkg_path}/{main_cls}.java",
                f"src/main/kotlin/{pkg_path}/{main_cls}.kt",
            )
        ] = _generate_single_loader_kotlin_entrypoint(loader, config)
    else:
        cb_common_imports = (
            f"import {pkg}.config.ModConfig\n"
            f"import io.github.xorberto.configbuilder.ConfigBuilder\n"
            if config.use_config_builder
            else ""
        )
        cb_common_prop = "    lateinit var CONFIG: ModConfig\n\n" if config.use_config_builder else ""
        cb_common_init = (
            "        CONFIG = ConfigBuilder.builder(::ModConfig)\n"
            '            .path(Services.PLATFORM.getConfigDirectory().resolve("${Constants.MOD_ID}.properties"))\n'
            "            .build()\n"
            '        Constants.LOG.info("Loaded config (enabled={})", CONFIG.enabled.get())\n\n'
            if config.use_config_builder
            else ""
        )
        kotlin_sources.update(
            {
                (
                    f"common/src/main/java/{pkg_path}/platform/services/IPlatformHelper.java",
                    f"common/src/main/kotlin/{pkg_path}/platform/services/IPlatformHelper.kt",
                ): (
                    f"package {pkg}.platform.services\n\n"
                    f"import java.nio.file.Path\n\n"
                    f"interface IPlatformHelper {{\n"
                    f"    fun getConfigDirectory(): Path\n"
                    f"    fun getPlatformName(): String\n"
                    f"    fun isModLoaded(modId: String): Boolean\n"
                    f"    fun isDevelopmentEnvironment(): Boolean\n\n"
                    f"    fun getEnvironmentName(): String {{\n"
                    f'        return if (isDevelopmentEnvironment()) "development" else "production"\n'
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"common/src/main/java/{pkg_path}/platform/Services.java",
                    f"common/src/main/kotlin/{pkg_path}/platform/Services.kt",
                ): (
                    f"package {pkg}.platform\n\n"
                    f"import {pkg}.Constants\n"
                    f"import {pkg}.platform.services.IPlatformHelper\n"
                    f"import java.util.ServiceLoader\n\n"
                    f"object Services {{\n"
                    f"    @JvmField\n"
                    f"    val PLATFORM: IPlatformHelper = load(IPlatformHelper::class.java)\n\n"
                    f"    fun <T> load(clazz: Class<T>): T {{\n"
                    f"        val loadedService = ServiceLoader.load(clazz, Services::class.java.classLoader)\n"
                    f"            .findFirst()\n"
                    f'            .orElseThrow {{ NullPointerException("Failed to load service for ${{clazz.name}}") }}\n'
                    f'        Constants.LOG.debug("Loaded {{}} for service {{}}", loadedService, clazz)\n'
                    f"        return loadedService\n"
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"common/src/main/java/{pkg_path}/CommonClass.java",
                    f"common/src/main/kotlin/{pkg_path}/CommonClass.kt",
                ): (
                    f"package {pkg}\n\n"
                    f"{cb_common_imports}"
                    f"import {pkg}.platform.Services\n"
                    f"import net.minecraft.core.registries.BuiltInRegistries\n"
                    f"import net.minecraft.world.item.Items\n\n"
                    f"object CommonClass {{\n"
                    f"{cb_common_prop}"
                    f"    fun init() {{\n"
                    f"{cb_common_init}"
                    f"        Constants.LOG.info(\n"
                    f'            "Hello from Common init on {{}}! we are currently in a {{}} environment!",\n'
                    f"            Services.PLATFORM.getPlatformName(),\n"
                    f"            Services.PLATFORM.getEnvironmentName()\n"
                    f"        )\n"
                    f'        Constants.LOG.info("The ID for diamonds is {{}}", BuiltInRegistries.ITEM.getKey(Items.DIAMOND))\n\n'
                    f'        if (Services.PLATFORM.isModLoaded("{config.mod_id}")) {{\n'
                    f'            Constants.LOG.info("Hello to {config.mod_id}")\n'
                    f"        }}\n"
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"fabric/src/main/java/{pkg_path}/{main_cls}.java",
                    f"fabric/src/main/kotlin/{pkg_path}/{main_cls}.kt",
                ): (
                    f"package {pkg}\n\n"
                    f"import net.fabricmc.api.ModInitializer\n\n"
                    f"object {main_cls} : ModInitializer {{\n"
                    f"    override fun onInitialize() {{\n"
                    f'        Constants.LOG.info("Hello Fabric world!")\n'
                    f"        CommonClass.init()\n"
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"fabric/src/main/java/{pkg_path}/platform/FabricPlatformHelper.java",
                    f"fabric/src/main/kotlin/{pkg_path}/platform/FabricPlatformHelper.kt",
                ): (
                    f"package {pkg}.platform\n\n"
                    f"import {pkg}.platform.services.IPlatformHelper\n"
                    f"import net.fabricmc.loader.api.FabricLoader\n"
                    f"import java.nio.file.Path\n\n"
                    f"class FabricPlatformHelper : IPlatformHelper {{\n"
                    f"    override fun getConfigDirectory(): Path = FabricLoader.getInstance().configDir\n"
                    f'    override fun getPlatformName(): String = "Fabric"\n'
                    f"    override fun isModLoaded(modId: String): Boolean = FabricLoader.getInstance().isModLoaded(modId)\n"
                    f"    override fun isDevelopmentEnvironment(): Boolean = FabricLoader.getInstance().isDevelopmentEnvironment\n"
                    f"}}\n"
                ),
                (
                    f"neoforge/src/main/java/{pkg_path}/{main_cls}.java",
                    f"neoforge/src/main/kotlin/{pkg_path}/{main_cls}.kt",
                ): (
                    f"package {pkg}\n\n"
                    f"import net.neoforged.bus.api.IEventBus\n"
                    f"import net.neoforged.fml.common.Mod\n\n"
                    f"@Mod(Constants.MOD_ID)\n"
                    f"object {main_cls} {{\n"
                    f"    init {{\n"
                    f'        Constants.LOG.info("Hello NeoForge world!")\n'
                    f"        CommonClass.init()\n"
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"neoforge/src/main/java/{pkg_path}/platform/NeoForgePlatformHelper.java",
                    f"neoforge/src/main/kotlin/{pkg_path}/platform/NeoForgePlatformHelper.kt",
                ): (
                    f"package {pkg}.platform\n\n"
                    f"import {pkg}.platform.services.IPlatformHelper\n"
                    f"import net.neoforged.fml.ModList\n"
                    f"import net.neoforged.fml.loading.FMLLoader\n"
                    f"import net.neoforged.fml.loading.FMLPaths\n"
                    f"import java.nio.file.Path\n\n"
                    f"class NeoForgePlatformHelper : IPlatformHelper {{\n"
                    f"    override fun getConfigDirectory(): Path = FMLPaths.CONFIGDIR.get()\n"
                    f'    override fun getPlatformName(): String = "NeoForge"\n'
                    f"    override fun isModLoaded(modId: String): Boolean = ModList.get().isLoaded(modId)\n"
                    f"    override fun isDevelopmentEnvironment(): Boolean = !FMLLoader.getCurrent().isProduction\n"
                    f"}}\n"
                ),
                (
                    f"forge/src/main/java/{pkg_path}/{main_cls}.java",
                    f"forge/src/main/kotlin/{pkg_path}/{main_cls}.kt",
                ): (
                    f"package {pkg}\n\n"
                    f"import net.minecraftforge.fml.common.Mod\n"
                    f"import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext\n\n"
                    f"@Mod(Constants.MOD_ID)\n"
                    f"class {main_cls}(context: FMLJavaModLoadingContext) {{\n"
                    f"    init {{\n"
                    f'        Constants.LOG.info("Hello Forge world!")\n'
                    f"        CommonClass.init()\n"
                    f"    }}\n"
                    f"}}\n"
                ),
                (
                    f"forge/src/main/java/{pkg_path}/platform/ForgePlatformHelper.java",
                    f"forge/src/main/kotlin/{pkg_path}/platform/ForgePlatformHelper.kt",
                ): (
                    f"package {pkg}.platform\n\n"
                    f"import {pkg}.platform.services.IPlatformHelper\n"
                    f"import net.minecraftforge.fml.ModList\n"
                    f"import net.minecraftforge.fml.loading.FMLLoader\n"
                    f"import net.minecraftforge.fml.loading.FMLPaths\n"
                    f"import java.nio.file.Path\n\n"
                    f"class ForgePlatformHelper : IPlatformHelper {{\n"
                    f"    override fun getConfigDirectory(): Path = FMLPaths.CONFIGDIR.get()\n"
                    f'    override fun getPlatformName(): String = "Forge"\n'
                    f"    override fun isModLoaded(modId: String): Boolean = ModList.isLoaded(modId)\n"
                    f"    override fun isDevelopmentEnvironment(): Boolean = !FMLLoader.isProduction()\n"
                    f"}}\n"
                ),
            }
        )

    for (java_path, kt_path), kt_source in kotlin_sources.items():
        if java_path in output_files:
            output_files.pop(java_path)
            _record_removed(java_path, removed_paths)
            output_files[kt_path] = kt_source.encode("utf-8")
            _record_created(kt_path, created_paths)


def _extract_groovy_plugin_version(text: str, plugin_id: str, default: str) -> str:
    m = re.search(
        rf"""id\s*\(?\s*['"]{re.escape(plugin_id)}['"]\s*\)?\s+version\s+['"]([^'"]+)['"]""",
        text,
    )
    return m.group(1) if m else default


def _apply_kotlin_dsl(
    output_files: dict[str, bytes],
    config: TemplateConfig,
    removed_paths: list[str],
    created_paths: list[str],
    modified_paths: list[str],
) -> None:
    """Convert Groovy Gradle build scripts (.gradle) to Kotlin DSL (.gradle.kts)."""
    selected_loaders = parse_loaders(config.loaders)
    is_single = len(selected_loaders) == 1
    has_fabric = "fabric" in selected_loaders
    has_neoforge = "neoforge" in selected_loaders
    has_forge = "forge" in selected_loaders

    settings_txt = output_files.get("settings.gradle", b"").decode("utf-8", errors="replace")
    root_bg_txt = output_files.get("build.gradle", b"").decode("utf-8", errors="replace")
    common_bg_txt = output_files.get("common/build.gradle", b"").decode("utf-8", errors="replace")

    foojay_ver = _extract_groovy_plugin_version(
        settings_txt, "org.gradle.toolchains.foojay-resolver-convention", "1.0.0"
    )
    loom_ver = _extract_groovy_plugin_version(root_bg_txt, "net.fabricmc.fabric-loom", "1.18.1")
    moddev_ver = _extract_groovy_plugin_version(root_bg_txt, "net.neoforged.moddev", "2.0.147")
    fg_ver = _extract_groovy_plugin_version(root_bg_txt, "net.minecraftforge.gradle", "7.0.41")
    shadow_ver = _extract_groovy_plugin_version(root_bg_txt, "com.gradleup.shadow", "9.6.1")
    mod_plugin_ver = _extract_groovy_plugin_version(root_bg_txt, "io.github.xorberto.mod", "1.0.0")
    kotlin_ver = _extract_groovy_plugin_version(root_bg_txt, "org.jetbrains.kotlin.jvm", "2.4.21")

    m_mixin = re.search(r"""sponge-mixin:([^'"]+)""", common_bg_txt)
    sponge_mixin_ver = m_mixin.group(1) if m_mixin else "0.17.3+mixin.0.8.7"
    m_me = re.search(r"""mixinextras-common:([^'"]+)""", common_bg_txt)
    mixinextras_ver = m_me.group(1) if m_me else "0.5.3"
    m_asm = re.search(r"""org\.ow2\.asm:\$\{artifact\}:([^'"]+)""", common_bg_txt)
    asm_ver = m_asm.group(1) if m_asm else "9.11.1"

    fabric_repo_kts = (
        "        exclusiveContent {\n"
        "            forRepository {\n"
        "                maven {\n"
        '                    name = "Fabric"\n'
        '                    url = uri("https://maven.fabricmc.net")\n'
        "                }\n"
        "            }\n"
        "            filter {\n"
        '                includeGroupAndSubgroups("net.fabricmc")\n'
        "            }\n"
        "        }\n"
        if has_fabric
        else ""
    )
    forge_repo_kts = (
        "        maven {\n"
        '            name = "Forge"\n'
        '            url = uri("https://maven.minecraftforge.net")\n'
        "        }\n"
        if has_forge
        else ""
    )
    include_lines = (
        ""
        if is_single
        else 'include("common")\n' + "".join(f'include("{loader}")\n' for loader in selected_loaders)
    )

    settings_kts = (
        "pluginManagement {\n"
        "    repositories {\n"
        "        gradlePluginPortal()\n"
        "        mavenCentral()\n"
        "        maven {\n"
        '            name = "GitHubPackages"\n'
        '            url = uri("https://maven.pkg.github.com/xorberto/mod-gradle-scripts")\n'
        "            credentials {\n"
        '                username = providers.gradleProperty("gpr.user")\n'
        '                    .orElse(providers.environmentVariable("GITHUB_ACTOR"))\n'
        "                    .orNull\n"
        '                password = providers.gradleProperty("gpr.key")\n'
        '                    .orElse(providers.environmentVariable("GITHUB_TOKEN"))\n'
        "                    .orNull\n"
        "            }\n"
        "            content {\n"
        '                includeGroupAndSubgroups("io.github.xorberto")\n'
        "            }\n"
        "        }\n"
        f"{fabric_repo_kts}"
        f"{forge_repo_kts}"
        "    }\n"
        "}\n\n"
        "plugins {\n"
        f'    id("org.gradle.toolchains.foojay-resolver-convention") version "{foojay_ver}"\n'
        "}\n\n"
        f'rootProject.name = "{config.mod_id}"\n'
        f"{include_lines}"
    )

    indent = "                " if is_single else "                "
    loader_expand_entries = ""
    if has_fabric:
        loader_expand_entries += (
            '                "fabric_version" to project.property("fabric_api_version"),\n'
            '                "fabric_api_version" to project.property("fabric_api_version"),\n'
            '                "fabric_loader_version" to project.property("fabric_loader_version"),\n'
        )
    if has_neoforge:
        loader_expand_entries += (
            '                "neoforge_version" to project.property("neoforge_version"),\n'
            '                "neoforge_loader_version_range" to project.property("neoforge_loader_version_range"),\n'
        )
    if has_forge:
        loader_expand_entries += (
            '                "forge_version" to project.property("forge_version"),\n'
            '                "forge_loader_version_range" to project.property("forge_loader_version_range"),\n'
        )

    kotlin_expand_entries = ""
    if config.use_kotlin:
        if has_fabric:
            kotlin_expand_entries += '                "fabric_language_kotlin_version" to project.property("fabric_language_kotlin_version"),\n'
        if has_neoforge:
            kotlin_expand_entries += '                "kotlin_for_neoforge_version" to project.property("kotlin_for_neoforge_version"),\n'
        if has_forge:
            kotlin_expand_entries += '                "kotlin_for_forge_version" to project.property("kotlin_for_forge_version"),\n'
        if has_neoforge or has_forge:
            kotlin_expand_entries += '                "kotlin_for_forge_loader_range" to project.property("kotlin_for_forge_loader_range"),\n'

    process_resources_body = (
        "        tasks.withType<ProcessResources>().configureEach {\n"
        "            val expandProps = mapOf<String, Any?>(\n"
        '                "version" to project.version,\n'
        '                "group" to project.group,\n'
        '                "minecraft_version" to project.property("minecraft_version"),\n'
        '                "minecraft_version_range" to project.property("minecraft_version_range"),\n'
        f"{loader_expand_entries}"
        '                "mod_name" to project.property("mod_name"),\n'
        '                "mod_author" to project.property("mod_author"),\n'
        '                "mod_id" to project.property("mod_id"),\n'
        '                "license" to project.property("license"),\n'
        '                "description" to (project.findProperty("description")?.toString() ?: ""),\n'
        '                "credits" to (project.findProperty("credits")?.toString() ?: ""),\n'
        '                "display_url" to (project.findProperty("display_url")?.toString() ?: ""),\n'
        '                "sources_url" to (project.findProperty("sources_url")?.toString() ?: ""),\n'
        '                "issue_tracker_url" to (project.findProperty("issue_tracker_url")?.toString() ?: ""),\n'
        '                "update_json_url" to (project.findProperty("update_json_url")?.toString() ?: ""),\n'
        f"{kotlin_expand_entries}"
        '                "java_version" to project.property("java_version")\n'
        "            )\n\n"
        "            val jsonExpandProps = expandProps.mapValues { (_, value) ->\n"
        '                if (value is String) value.replace("\\n", "\\\\\\\\n") else value\n'
        "            }\n\n"
    )

    if is_single:
        loader = selected_loaders[0]
        if loader == "fabric":
            plugins_block = (
                "plugins {\n"
                f'    id("net.fabricmc.fabric-loom") version "{loom_ver}"\n'
                + (f'    id("com.gradleup.shadow") version "{shadow_ver}"\n' if config.use_config_builder else "")
                + (f'    id("org.jetbrains.kotlin.jvm") version "{kotlin_ver}"\n' if config.use_kotlin else "")
                + f'    id("io.github.xorberto.mod") version "{mod_plugin_ver}"\n'
                "}\n\n"
            )
            extra_kts = ""
            matchers_kts = (
                '            filesMatching(listOf("pack.mcmeta", "fabric.mod.json", "*.mixins.json")) {\n'
                "                expand(jsonExpandProps)\n"
                "            }\n\n"
                "            inputs.properties(expandProps)\n\n"
                "            doLast {\n"
                '                val fabricModJson = file("$destinationDir/fabric.mod.json")\n'
                "                if (fabricModJson.exists()) {\n"
                '                    @Suppress("UNCHECKED_CAST")\n'
                "                    val json = groovy.json.JsonSlurper().parse(fabricModJson) as MutableMap<String, Any?>\n"
                '                    val contact = json["contact"] as? MutableMap<String, Any?>\n'
                "                    if (contact != null) {\n"
                "                        contact.values.removeIf { it is String && it.isBlank() }\n"
                "                        if (contact.isEmpty()) {\n"
                '                            json.remove("contact")\n'
                "                        }\n"
                "                    }\n"
                "                    fabricModJson.writeText(\n"
                '                        groovy.json.JsonOutput.prettyPrint(groovy.json.JsonOutput.toJson(json)) + "\\n",\n'
                "                        Charsets.UTF_8\n"
                "                    )\n"
                "                }\n"
                "            }\n"
            )
        elif loader == "neoforge":
            plugins_block = (
                "plugins {\n"
                f'    id("net.neoforged.moddev") version "{moddev_ver}"\n'
                + (f'    id("com.gradleup.shadow") version "{shadow_ver}"\n' if config.use_config_builder else "")
                + (f'    id("org.jetbrains.kotlin.jvm") version "{kotlin_ver}"\n' if config.use_kotlin else "")
                + f'    id("io.github.xorberto.mod") version "{mod_plugin_ver}"\n'
                "}\n\n"
            )
            extra_kts = (
                'val modId = project.property("mod_id").toString()\n\n'
                "neoForge {\n"
                "    runs {\n"
                '        register("data") {\n'
                "            clientData()\n"
                '            gameDirectory.set(file("run/data"))\n'
                "            programArguments.addAll(\n"
                '                "--mod", modId,\n'
                '                "--all",\n'
                '                "--output", file("src/generated/resources/").absolutePath,\n'
                '                "--existing", file("src/main/resources/").absolutePath\n'
                "            )\n"
                "        }\n"
                "    }\n"
                "}\n\n"
                'sourceSets.named("main") {\n'
                '    resources.srcDir("src/generated/resources")\n'
                "}\n\n"
            )
            matchers_kts = (
                '            filesMatching(listOf("META-INF/neoforge.mods.toml")) {\n'
                "                expand(expandProps)\n"
                "                filter { line ->\n"
                '                    if (Regex("^\\\\s*[A-Za-z0-9_]+\\\\s*=\\\\s*\\"\\\\s*\\"(\\\\s*#.*)?$").matches(line)) null else line\n'
                "                }\n"
                "            }\n\n"
                '            filesMatching(listOf("pack.mcmeta", "*.mixins.json")) {\n'
                "                expand(jsonExpandProps)\n"
                "            }\n\n"
                "            inputs.properties(expandProps)\n"
            )
        else:  # forge
            plugins_block = (
                "plugins {\n"
                f'    id("net.minecraftforge.gradle") version "{fg_ver}"\n'
                + (f'    id("com.gradleup.shadow") version "{shadow_ver}"\n' if config.use_config_builder else "")
                + (f'    id("org.jetbrains.kotlin.jvm") version "{kotlin_ver}"\n' if config.use_kotlin else "")
                + f'    id("io.github.xorberto.mod") version "{mod_plugin_ver}"\n'
                "}\n\n"
            )
            extra_kts = ""
            matchers_kts = (
                '            filesMatching(listOf("META-INF/mods.toml")) {\n'
                "                expand(expandProps)\n"
                "                filter { line ->\n"
                '                    if (Regex("^\\\\s*[A-Za-z0-9_]+\\\\s*=\\\\s*\\"\\\\s*\\"(\\\\s*#.*)?$").matches(line)) null else line\n'
                "                }\n"
                "            }\n\n"
                '            filesMatching(listOf("pack.mcmeta", "*.mixins.json")) {\n'
                "                expand(jsonExpandProps)\n"
                "            }\n\n"
                "            inputs.properties(expandProps)\n"
            )

        root_kts = (
            plugins_block
            + extra_kts
            + "afterEvaluate {\n"
            + process_resources_body
            + matchers_kts
            + "        }\n"
            + "}\n"
        )
        kts_map = {
            "settings.gradle": ("settings.gradle.kts", settings_kts),
            "build.gradle": ("build.gradle.kts", root_kts),
        }
    else:
        root_plugins = ["plugins {\n"]
        if has_fabric:
            root_plugins.append(f'    id("net.fabricmc.fabric-loom") version "{loom_ver}" apply false\n')
        root_plugins.append(f'    id("net.neoforged.moddev") version "{moddev_ver}" apply false\n')
        if has_forge:
            root_plugins.append(f'    id("net.minecraftforge.gradle") version "{fg_ver}" apply false\n')
        root_plugins.append(f'    id("com.gradleup.shadow") version "{shadow_ver}" apply false\n')
        if config.use_kotlin:
            root_plugins.append(f'    id("org.jetbrains.kotlin.jvm") version "{kotlin_ver}" apply false\n')
        root_plugins.append(f'    id("io.github.xorberto.mod") version "{mod_plugin_ver}" apply false\n')
        root_plugins.append("}\n\n")

        root_kts = (
            "".join(root_plugins)
            + "subprojects {\n"
            + "    afterEvaluate {\n"
            + process_resources_body
            + '            filesMatching(listOf("META-INF/mods.toml", "META-INF/neoforge.mods.toml")) {\n'
            + "                expand(expandProps)\n"
            + "                filter { line ->\n"
            + '                    if (Regex("^\\\\s*[A-Za-z0-9_]+\\\\s*=\\\\s*\\"\\\\s*\\"(\\\\s*#.*)?$").matches(line)) null else line\n'
            + "                }\n"
            + "            }\n\n"
            + '            filesMatching(listOf("pack.mcmeta", "fabric.mod.json", "*.mixins.json")) {\n'
            + "                expand(jsonExpandProps)\n"
            + "            }\n\n"
            + "            inputs.properties(expandProps)\n\n"
            + "            doLast {\n"
            + '                val fabricModJson = file("$destinationDir/fabric.mod.json")\n'
            + "                if (fabricModJson.exists()) {\n"
            + '                    @Suppress("UNCHECKED_CAST")\n'
            + "                    val json = groovy.json.JsonSlurper().parse(fabricModJson) as MutableMap<String, Any?>\n"
            + '                    val contact = json["contact"] as? MutableMap<String, Any?>\n'
            + "                    if (contact != null) {\n"
            + "                        contact.values.removeIf { it is String && it.isBlank() }\n"
            + "                        if (contact.isEmpty()) {\n"
            + '                            json.remove("contact")\n'
            + "                        }\n"
            + "                    }\n"
            + "                    fabricModJson.writeText(\n"
            + '                        groovy.json.JsonOutput.prettyPrint(groovy.json.JsonOutput.toJson(json)) + "\\n",\n'
            + "                        Charsets.UTF_8\n"
            + "                    )\n"
            + "                }\n"
            + "            }\n"
            + "        }\n"
            + "    }\n"
            + "}\n"
        )

        kotlin_apply = '    id("org.jetbrains.kotlin.jvm")\n' if config.use_kotlin else ""

        common_kts = (
            "plugins {\n"
            '    id("net.neoforged.moddev")\n'
            f"{kotlin_apply}"
            '    id("io.github.xorberto.mod")\n'
            "}\n\n"
            "dependencies {\n"
            f'    compileOnly("net.fabricmc:sponge-mixin:{sponge_mixin_ver}")\n'
            f'    compileOnly("io.github.llamalad7:mixinextras-common:{mixinextras_ver}")\n'
            f'    annotationProcessor("io.github.llamalad7:mixinextras-common:{mixinextras_ver}")\n\n'
            "    constraints {\n"
            '        listOf("asm", "asm-tree", "asm-commons", "asm-util", "asm-analysis").forEach { artifact ->\n'
            f'            add("compileOnly", "org.ow2.asm:$artifact:{asm_ver}")\n'
            "        }\n"
            "    }\n"
            "}\n"
        )

        fabric_kts = (
            "plugins {\n"
            '    id("net.fabricmc.fabric-loom")\n'
            '    id("com.gradleup.shadow")\n'
            f"{kotlin_apply}"
            '    id("io.github.xorberto.mod")\n'
            "}\n"
        )

        neoforge_kts = (
            "plugins {\n"
            '    id("net.neoforged.moddev")\n'
            '    id("com.gradleup.shadow")\n'
            f"{kotlin_apply}"
            '    id("io.github.xorberto.mod")\n'
            "}\n\n"
            "val modId = project.property(\"mod_id\").toString()\n\n"
            "neoForge {\n"
            "    runs {\n"
            '        register("data") {\n'
            "            clientData()\n"
            '            gameDirectory.set(file("run/data"))\n'
            "            programArguments.addAll(\n"
            '                "--mod", modId,\n'
            '                "--all",\n'
            '                "--output", file("src/generated/resources/").absolutePath,\n'
            '                "--existing", file("src/main/resources/").absolutePath\n'
            "            )\n"
            "        }\n"
            "    }\n"
            "}\n\n"
            'sourceSets.named("main") {\n'
            '    resources.srcDir("src/generated/resources")\n'
            "}\n"
        )

        forge_kts = (
            "plugins {\n"
            '    id("net.minecraftforge.gradle")\n'
            '    id("com.gradleup.shadow")\n'
            f"{kotlin_apply}"
            '    id("io.github.xorberto.mod")\n'
            "}\n"
        )

        kts_map = {
            "settings.gradle": ("settings.gradle.kts", settings_kts),
            "build.gradle": ("build.gradle.kts", root_kts),
            "common/build.gradle": ("common/build.gradle.kts", common_kts),
            "fabric/build.gradle": ("fabric/build.gradle.kts", fabric_kts),
            "neoforge/build.gradle": ("neoforge/build.gradle.kts", neoforge_kts),
            "forge/build.gradle": ("forge/build.gradle.kts", forge_kts),
        }

    for groovy_path, (kts_path, kts_content) in kts_map.items():
        if groovy_path in output_files:
            output_files.pop(groovy_path)
            _record_removed(groovy_path, removed_paths)
            output_files[kts_path] = kts_content.encode("utf-8")
            _record_created(kts_path, created_paths)

    if ".gitattributes" in output_files:
        ga_text = output_files[".gitattributes"].decode("utf-8", errors="replace")
        if "*.gradle.kts" not in ga_text:
            ga_text = ga_text.replace(
                "*.gradle text eol=crlf",
                "*.gradle text eol=crlf\n*.gradle.kts text eol=lf",
            )
            output_files[".gitattributes"] = ga_text.encode("utf-8")
            _record_modified(".gitattributes", modified_paths)


def transform_project(
    files: dict[str, bytes], config: TemplateConfig
) -> TransformResult:
    """Transform an in-memory template repository according to ``config``."""
    errors = config.validate()
    if errors:
        raise ValueError("Invalid configuration:\n- " + "\n- ".join(errors))

    normalized_input = {_normalize_rel_path(k): v for k, v in files.items()}
    selected_loaders = parse_loaders(config.loaders)
    available_loaders = detect_available_loaders(normalized_input)
    if available_loaders:
        missing = [l for l in selected_loaders if l not in available_loaders]
        if missing:
            raise ValueError(
                f"Selected loader(s) not available in this template: {', '.join(missing)}. "
                f"Available loaders: {', '.join(available_loaders)}."
            )

    meta = detect_template_metadata(normalized_input)

    old_mod_id = meta["old_mod_id"]
    old_mod_name = meta["old_mod_name"]
    old_maven_group = meta["old_maven_group"]
    old_main_class = meta["old_main_class"]
    mc_version = meta["minecraft_version"]

    resolved_version = compute_version(
        config.version_schema,
        custom_version=config.custom_version,
        mc_version=mc_version,
        today=config.today,
        calver_format=config.calver_format,
        initial_version=config.initial_version,
    )
    resolved_spdx, license_text = generate_license_text(
        config.license_id,
        authors=config.authors,
        year=config.year,
        custom_spdx=config.custom_license_spdx,
        custom_text=config.custom_license_text,
        mod_name=config.mod_name,
    )

    output_files: dict[str, bytes] = {}
    seen_lower: dict[str, str] = {}
    renamed_paths: list[tuple[str, str]] = []
    removed_paths: list[str] = []
    created_paths: list[str] = []
    modified_paths: list[str] = []

    for orig_path in sorted(normalized_input):
        data = normalized_input[orig_path]
        if config.exclude_generator_files and _is_generator_path(orig_path):
            removed_paths.append(orig_path)
            continue

        top_dir = orig_path.split("/", 1)[0]
        if top_dir in SUPPORTED_LOADERS and top_dir not in selected_loaders:
            removed_paths.append(orig_path)
            continue

        new_path = _compute_new_path(
            orig_path,
            old_mod_id=old_mod_id,
            new_mod_id=config.mod_id,
            old_maven_group=old_maven_group,
            new_maven_group=config.maven_group,
            old_main_class=old_main_class,
            new_main_class=config.main_class,
        )

        lower_key = new_path.lower()
        if lower_key in seen_lower:
            raise ValueError(
                f"Case-insensitive path collision: '{seen_lower[lower_key]}' and '{new_path}'."
            )
        seen_lower[lower_key] = new_path

        if new_path != orig_path:
            renamed_paths.append((orig_path, new_path))

        if _is_binary_content(new_path, data):
            output_files[new_path] = data
            continue

        text = data.decode("utf-8")
        new_text = text
        posix = PurePosixPath(new_path)
        name = posix.name

        if new_path == "gradle.properties":
            new_text = _transform_gradle_properties(
                text, config, resolved_version, resolved_spdx
            )
        elif new_path in ("settings.gradle", "settings.gradle.kts"):
            new_text = _transform_settings_gradle(text, config.mod_id)
        elif name == "fabric.mod.json":
            new_text = _transform_fabric_mod_json(
                text, config, old_mod_id, old_maven_group, old_main_class
            )
        elif new_path.endswith("META-INF/neoforge.mods.toml") or new_path.endswith(
            "META-INF/mods.toml"
        ):
            new_text = _transform_mods_toml(text, config)
        elif name.endswith(".mixins.json"):
            new_text = _transform_mixins_json(
                text, old_mod_id, config.mod_id, old_maven_group, config.maven_group
            )
        elif "/META-INF/services/" in new_path:
            new_text = _transform_service_file(
                text, old_maven_group, config.maven_group
            )
        elif name.endswith(".accesswidener") or new_path.endswith(
            "META-INF/accesstransformer.cfg"
        ):
            new_text = _transform_access_file(
                text, old_maven_group, config.maven_group
            )
        elif new_path == "gradle/libs.versions.toml":
            new_text = text.replace(old_maven_group, config.maven_group).replace(
                old_mod_id, config.mod_id
            )
        elif posix.suffix in (".java", ".kt"):
            new_text = _transform_jvm_source(
                text,
                old_mod_id=old_mod_id,
                new_mod_id=config.mod_id,
                old_mod_name=old_mod_name,
                new_mod_name=config.mod_name,
                old_maven_group=old_maven_group,
                new_maven_group=config.maven_group,
                old_main_class=old_main_class,
                new_main_class=config.main_class,
            )
        elif name == "pack.mcmeta":
            new_text = text.replace(old_mod_id, config.mod_id).replace(
                old_mod_name, config.mod_name
            )
        elif "/assets/" in new_path or "/data/" in new_path:
            new_text = re.sub(
                rf"\b{re.escape(old_mod_id)}\b", config.mod_id, text
            ).replace(old_mod_name, config.mod_name)

        new_bytes = new_text.encode("utf-8")
        output_files[new_path] = new_bytes
        if new_bytes != data:
            modified_paths.append(new_path)

    # Always generate/update LICENSE and README.md
    license_bytes = license_text.encode("utf-8")
    if "LICENSE" in output_files:
        if output_files["LICENSE"] != license_bytes:
            modified_paths.append("LICENSE")
    else:
        created_paths.append("LICENSE")
    output_files["LICENSE"] = license_bytes

    _apply_config_builder_toggle(
        output_files,
        config,
        removed_paths,
        modified_paths,
    )

    _apply_loader_selection(
        output_files,
        config,
        renamed_paths,
        removed_paths,
        created_paths,
        modified_paths,
    )

    if config.use_kotlin:
        _apply_kotlin_language(
            output_files,
            config,
            mc_version,
            removed_paths,
            created_paths,
            modified_paths,
        )

    if config.use_kotlin_dsl:
        _apply_kotlin_dsl(
            output_files,
            config,
            removed_paths,
            created_paths,
            modified_paths,
        )

    readme_bytes = _generate_readme(
        config, mc_version, resolved_version, resolved_spdx
    ).encode("utf-8")
    if "README.md" in output_files:
        if output_files["README.md"] != readme_bytes:
            modified_paths.append("README.md")
    else:
        created_paths.append("README.md")
    output_files["README.md"] = readme_bytes

    return TransformResult(
        files=output_files,
        renamed_paths=renamed_paths,
        removed_paths=removed_paths,
        created_paths=created_paths,
        modified_paths=modified_paths,
        resolved_version=resolved_version,
        resolved_license_spdx=resolved_spdx,
        minecraft_version=mc_version,
        loaders=selected_loaders,
        use_config_builder=config.use_config_builder,
        template_metadata=meta,
    )


def zip_bytes_to_files(zip_bytes: bytes, strip_top_dir: bool = True) -> dict[str, bytes]:
    """Extract a zip archive in memory into ``dict[str, bytes]``."""
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = [info.filename for info in zf.infolist() if not info.is_dir()]
        top_prefix = ""
        if strip_top_dir and names:
            first_parts = {name.split("/", 1)[0] for name in names if "/" in name}
            if len(first_parts) == 1 and all("/" in name for name in names):
                top_prefix = next(iter(first_parts)) + "/"

        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename
            if top_prefix and rel.startswith(top_prefix):
                rel = rel[len(top_prefix) :]
            rel = _normalize_rel_path(rel)
            if rel:
                files[rel] = zf.read(info.filename)
    return files


def files_to_zip_bytes(files: dict[str, bytes], root_dir: str = "") -> bytes:
    """Bundle ``dict[str, bytes]`` into an in-memory zip archive."""
    buf = io.BytesIO()
    prefix = root_dir.strip("/")
    now = datetime.datetime.now()
    timestamp = (
        max(now.year, 1980),
        now.month,
        now.day,
        now.hour,
        now.minute,
        now.second,
    )

    dir_paths: set[str] = set()
    if prefix:
        dir_paths.add(prefix)
    for rel_path in files:
        archive_path = f"{prefix}/{rel_path}" if prefix else rel_path
        parent = PurePosixPath(archive_path).parent
        while str(parent) not in ("", "."):
            dir_paths.add(parent.as_posix())
            parent = parent.parent

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dir_path in sorted(dir_paths):
            dir_info = zipfile.ZipInfo(f"{dir_path}/")
            dir_info.date_time = timestamp
            dir_info.create_system = 3
            dir_info.compress_type = zipfile.ZIP_STORED
            dir_info.external_attr = ((0o040755 & 0xFFFF) << 16) | 0x10
            zf.writestr(dir_info, b"")

        for rel_path in sorted(files):
            archive_path = f"{prefix}/{rel_path}" if prefix else rel_path
            info = zipfile.ZipInfo(archive_path)
            info.date_time = timestamp
            info.create_system = 3
            info.compress_type = zipfile.ZIP_DEFLATED
            if rel_path == "gradlew" or rel_path.endswith(".sh"):
                info.external_attr = (0o100755 & 0xFFFF) << 16
            else:
                info.external_attr = (0o100644 & 0xFFFF) << 16
            zf.writestr(info, files[rel_path])
    return buf.getvalue()


def transform_and_zip(
    files: dict[str, bytes], config_dict: dict[str, Any], root_dir: str = ""
) -> tuple[bytes, dict[str, Any]]:
    """Transform ``files`` using ``config_dict`` and return ``(zip_bytes, summary)``."""
    config = TemplateConfig.from_dict(config_dict)
    result = transform_project(files, config)
    zip_data = files_to_zip_bytes(result.files, root_dir=root_dir)
    return zip_data, result.summary_dict()


def audit_leftover_placeholders(
    files: dict[str, bytes],
    old_meta: dict[str, str],
    config: TemplateConfig,
) -> list[str]:
    """Return any unexpected leftover template identifiers in paths or text files."""
    findings: list[str] = []
    checks: list[tuple[str, str]] = []

    old_mod_id = old_meta.get("old_mod_id", "examplemod")
    old_maven_group = old_meta.get("old_maven_group", "com.example.examplemod")
    old_main_class = old_meta.get("old_main_class", "ExampleMod")
    old_mod_name = old_meta.get("old_mod_name", "ExampleMod")

    if old_mod_id and old_mod_id != config.mod_id:
        checks.append(("mod_id", old_mod_id))
    if old_maven_group and old_maven_group != config.maven_group:
        checks.append(("maven_group", old_maven_group))
    if old_main_class and old_main_class != config.main_class:
        checks.append(("main_class", old_main_class))
    if old_mod_name and old_mod_name != config.mod_name:
        checks.append(("mod_name", old_mod_name))

    checks.extend(
        [
            ("template_url", '"https://fabricmc.net/"'),
            ("template_url", "https://github.com/FabricMC/fabric-example-mod"),
            ("template_repo", "mod-template"),
        ]
    )

    for path in sorted(files):
        for label, needle in checks:
            if label in ("mod_id", "maven_group") and needle.lower() in path.lower():
                findings.append(f"Path '{path}' still contains {label} '{needle}'")

        data = files[path]
        if _is_binary_content(path, data):
            continue
        text = data.decode("utf-8")
        for label, needle in checks:
            if needle in text:
                findings.append(f"File '{path}' still contains {label} '{needle}'")

    return findings
