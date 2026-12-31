# Joystick Gremlin Ex (GEX) THIRD-PARTY LICENSE REFERENCES

## Third-Party Open-Source Software and License Notice

GremlinEx utilizes third-party software, libraries, frameworks, tools, and other components developed and maintained by independent projects and contributors.

These components are distributed or made available under their respective open-source or other applicable software licenses. All copyrights, trademarks, intellectual property rights, and associated ownership interests remain with their respective owners, authors, and contributors.

**Each third-party component is governed exclusively by the terms and conditions of its applicable original license.** Such terms may include requirements concerning copyright attribution, preservation of license notices, redistribution, modification, source-code availability, and other obligations.

The inclusion, use, reference, or distribution of third-party components with GremlinEx does not alter, replace, supersede, or waive any rights, restrictions, or obligations established by their original licenses.

GremlinEx does not claim ownership of third-party software or its associated intellectual property, except where explicitly stated.

Users and redistributors are responsible for complying with the applicable license terms of any third-party components they use, modify, or redistribute.

References to third-party projects and their licenses are provided for informational and attribution purposes. Where applicable, the original license texts and notices accompanying each component remain authoritative.

**Disclaimer:** Third-party software is provided subject to the warranty disclaimers and limitations of liability contained in its respective license. Nothing in this notice modifies those terms or limits any rights granted under the applicable licenses.

## Third-Party Open-Soure reference and licensing index

DIRECT PYTHON DEPENDENCIES (including documentation tools)
----------------------------------------------------------
01. dill
    https://pypi.org/project/dill/
02. hardware
    https://pypi.org/project/hardware/
03. mido
    https://pypi.org/project/mido/
04. pywin32
    https://pypi.org/project/pywin32/
05. pyttsx3
    https://pypi.org/project/pyttsx3/
06. QtAwesome
    https://pypi.org/project/QtAwesome/
07. pyside6
    https://pypi.org/project/pyside6/
08. twisted
    https://pypi.org/project/twisted/
09. anytree
    https://pypi.org/project/anytree/
10. python-rtmidi
    https://pypi.org/project/python-rtmidi/
11. hidapi
    https://pypi.org/project/hidapi/
12. hid
    https://pypi.org/project/hid/
13. psygnal
    https://pypi.org/project/psygnal/
14. lxml
    https://pypi.org/project/lxml/
15. msgpack
    https://pypi.org/project/msgpack/
16. graphviz
    https://pypi.org/project/graphviz/
17. sounddevice
    https://pypi.org/project/sounddevice/
18. soundfile
    https://pypi.org/project/soundfile/
19. numpy
    https://pypi.org/project/numpy/
20. av
    https://pypi.org/project/av/
21. scipy
    https://pypi.org/project/scipy/
22. psutil
    https://pypi.org/project/psutil/
23. pyrubberband
    https://pypi.org/project/pyrubberband/
24. edge-tts
    https://pypi.org/project/edge-tts/
25. audioop-lts
    https://pypi.org/project/audioop-lts/
26. pydub
    https://pypi.org/project/pydub/
27. pycountry
    https://pypi.org/project/pycountry/
28. faster_whisper
    https://pypi.org/project/faster_whisper/
29. ctranslate2
    https://pypi.org/project/ctranslate2/
30. huggingface_hub
    https://pypi.org/project/huggingface_hub/
31. onnxruntime
    https://pypi.org/project/onnxruntime/
32. rapidocr
    https://pypi.org/project/rapidocr/
33. opencv-python
    https://pypi.org/project/opencv-python/
34. pyclipper
    https://pypi.org/project/pyclipper/
35. Shapely
    https://pypi.org/project/Shapely/
36. PyYAML
    https://pypi.org/project/PyYAML/
37. Pillow
    https://pypi.org/project/Pillow/
38. tqdm
    https://pypi.org/project/tqdm/
39. omegaconf
    https://pypi.org/project/omegaconf/
40. colorlog
    https://pypi.org/project/colorlog/
41. six
    https://pypi.org/project/six/
42. requests
    https://pypi.org/project/requests/
43. winrt-Windows.Media.Ocr
    https://pypi.org/project/winrt-Windows.Media.Ocr/
44. winrt-Windows.Graphics.Imaging
    https://pypi.org/project/winrt-Windows.Graphics.Imaging/
45. winrt-Windows.Storage.Streams
    https://pypi.org/project/winrt-Windows.Storage.Streams/
46. winrt-Windows.Globalization
    https://pypi.org/project/winrt-Windows.Globalization/
47. filelock
    https://pypi.org/project/filelock/
48. objprint
    https://pypi.org/project/objprint/
49. frozendict
    https://pypi.org/project/frozendict/
50. rapidfuzz
    https://pypi.org/project/rapidfuzz/
51. sympy
    https://pypi.org/project/sympy/
52. pycaw
    https://pypi.org/project/pycaw/
53. OdenGraphQt
    https://pypi.org/project/OdenGraphQt/
54. mkdocs
    https://pypi.org/project/mkdocs/
55. mkdocs-material
    https://pypi.org/project/mkdocs-material/
56. mkdocs-glightbox
    https://pypi.org/project/mkdocs-glightbox/
57. mkdocs-autorefs
    https://pypi.org/project/mkdocs-autorefs/


## Additional External Components

OpenTrack (optional external application). GEX receives pose data using the
documented OpenTrack UDP protocol. OpenTrack contributors license most of the
project under ISC terms. See the upstream licensing file for component details.
[Project](https://github.com/opentrack/opentrack) |
[Licensing](https://github.com/opentrack/opentrack/blob/master/OPENTRACK-LICENSING.txt) |
[UDP protocol](https://github.com/opentrack/opentrack/wiki/UDP-Protocol).

FFmpeg (optional installer download; requirements.txt also notes FFmpeg
included in the distribution): https://ffmpeg.org/legal.html
Windows binary distributor: https://www.gyan.dev/ffmpeg/builds/
FFmpeg may be LGPL- or GPL-licensed depending on the exact build and
configuration. Retain the exact build's included license and notice files.

Legacy third-party references currently listed in the project:
Modern UI Icons, PyQt5, PyWin32, Qt5, ReportLab, vJoy.
See about/third_party_licenses.html for the existing list.

## HIDAPI and Virpil LED support

The Windows package includes [HIDAPI 0.15.0](https://github.com/libusb/hidapi/releases/tag/hidapi-0.15.0)
(`hidapi.dll`) and the [cython-hidapi Python binding](https://pypi.org/project/hidapi/).
The BSD terms for these components are included in [HIDAPI-BSD.txt](HIDAPI-BSD.txt)
and [cython-hidapi-BSD.txt](cython-hidapi-BSD.txt), respectively.

GEX provides its own Virpil LED control module. The optional VPC_LED_Control.exe
fallback uses a user-provided installation and is not included in the package.

## Switch sounds

GEX includes a distribution of the UI SFX set by Kenney Vleugels (www.kenney.nl)
https://opengameart.org/content/51-ui-sound-effects-buttons-switches-and-clicks

## Cloud Imperium Games Star Citizen Telemetry

GEX includes a telemetry connector for CIG (RSI) Star Citizen.
Terms of usage of the telemetry data, allowed and prohibited usage can be found at https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE.
