# A part of NonVisual Desktop Access (NVDA)
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.
# Copyright (C) 2008-2023 NV Access Limited, Babbage B.V, Bram Duvigneau
# Later modified to use pybrlapi according to GNU GPL rules
# Copyright (C) 2025 by Dalen Bernaca

"""
This is just a bit boosted old NVDA brltty driver.
"""

import os
import braille
import wx
import inputCore
import nvwave
from speech import speakMessage
from . import pybrlapi as brlapi
from logHandler import log
from time import sleep
from typing import List

try:
    from braille.display.driver  import BrailleDisplayDriver as _BrailleDisplayDriver
    from braille.display.gesture import BrailleDisplayGesture as _BrailleDisplayGesture
    from braille.input.gesture   import BrailleInputGesture as _BrailleInputGesture
except:
    from braille import BrailleDisplayDriver as _BrailleDisplayDriver, BrailleDisplayGesture as _BrailleDisplayGesture
    from brailleInput import BrailleInputGesture as _BrailleInputGesture

MyPath = os.path.dirname(os.path.abspath(__file__))
SOUND_CONNECTED    = os.path.join(MyPath, "sounds", "BDConnected.wav")
SOUND_DISCONNECTED = os.path.join(MyPath, "sounds", "BDDisconnected.wav")

class BrailleDisplayDriver (_BrailleDisplayDriver):
	"""
	brltty braille display driver.
	"""
	name = "brltty2"
	description = "brltty2"
	isThreadSafe = True

	# Type info for auto property: _get_brlapi_pipes
	brlapi_pipes: List[str]

	@classmethod
	def _get_brlapi_pipes(cls) -> List[str]:
		"""Get the BrlAPI named pipes

		Every BRLTTY instance with the BrlAPI enabled will have it's own named pipe to accept API connections.
		The brlapi.Connection constructor takes either a `host:port` argument or just `:port`.
		If only a port is given, this corresponds to the number at the end of the named pipe.
		"""
		return [pipe.name for pipe in os.scandir("//./pipe/") if pipe.name.startswith(BRLAPI_NAMED_PIPE_PREFIX)]

	@classmethod
	def check (cls):
		return True

	def __init__ (self):
		super().__init__()
		self._conn = brlapi.Client("192.168.1.100",
			auth_callback=lambda m: "nonsense\n",
			key_callback=self._handleKeyPresses,
			info_callback=self._device_pulse)
		self._conn.connect()
		self.device_present = False
		dsp = self.driverName
		if dsp.lower()!="nobraille":
			self.device_present = True
			wx.CallLater(40, nvwave.playWaveFile, SOUND_CONNECTED)
			wx.CallLater(80, braille.handler.message, f"{' '.join(dsp.split('_', 1))} over brltty at {self._conn.host}:{self._conn.port}")
		self._conn.enterTTYMode()
		# BRLTTY simulates key presses for braille typing keys, so let BRLTTY handle them.
		# NVDA may eventually implement this itself, but there's no reason to deny BRLTTY users this functionality in the meantime.
		#self._conn.ignoreKeys(brlapi.rangeType_type, (brlapi.KEY_TYPE_SYM,))
		self._conn.loop.add_timer(1.5, self._conn.send, (brlapi.PACKET_GETMODELID,))

	def terminate(self):
		super().terminate()
		try:
			# Give BRLTTY a chance to write the last piece of data to the display.
			sleep(0.05)
			self._conn.leaveTTYMode()
			self._conn.close()
		except:
			pass

	def _device_pulse (self, type, info):
		if type!=brlapi.PACKET_GETMODELID:
			return
		changed = info!=self._conn.model
		if changed and self.device_present:
			self.device_present = False
			wx.CallAfter(nvwave.playWaveFile, SOUND_DISCONNECTED)
			wx.CallAfter(wx.CallLater, 80, speakMessage, "Braille display disconnected")
			return
		if changed and not self.device_present:
			self.device_present = True
			wx.CallAfter(nvwave.playWaveFile, SOUND_CONNECTED)
			wx.CallAfter(wx.CallLater, 50, braille.handler.message, f"{' '.join(info.split('_', 1))} over brltty at {self._conn.host}:{self._conn.port}")

	def _get_displaySize (self):
		self.displaySize = ds = self._conn.getDisplaySize()
		return ds

	def _get_numCells(self):
		self.numCells = nc = self.displaySize[0]
		return nc

	def _get_numRows (self):
		self.numRows = nr = self.displaySize[1]
		return nr

	def _get_numCols (self):
		self.numCols = nc = self.displaySize[0]
		return nc

	def display (self, cells: List[int]):
		try:
			self._conn.writeDots(bytes(cells))
		except:
			nvwave.playWaveFile(SOUND_DISCONNECTED)

	def _get_driverName (self):
		m = "_".join(self._conn.getModelIdentifier().split())
		self.driverName = dn = self._conn.getDriverName()+("_"+m if m else "")
		return dn

	def _handleKeyPresses(self, key):
		try:
			key = key.expandKeyCode()
		except:
			return
		wx.CallAfter(self._onKeyPress, key)

	def _onKeyPress (self, key):
		keyType = key["type"]
		if keyType == "CMD":
			try:
				inputCore.manager.executeGesture(InputGesture(self.driverName, key["command"], key["argument"]))
			except inputCore.NoInputGestureAction:
				pass
		else:
			print(key)

	gestureMap = inputCore.GlobalGestureMap({
		"globalCommands.GlobalCommands": {
			"braille_scrollBack": (f"br({name}):fwinlt",),
			"braille_scrollForward": (f"br({name}):fwinrt",),
			"braille_previousLine": (f"br({name}):lnup",),
			"braille_nextLine": (f"br({name}):lndn",),
			"braille_routeTo": (f"br({name}):route",),
			"toggleInputHelp": (f"br({name}):learn"),
			"showGui": (f"br({name}):prefmenu",),
			"revertConfiguration": (f"br({name}):prefload",),
			"saveConfiguration": (f"br({name}):prefsave",),
			"dateTime": (f"br({name}):time",),
			"review_currentLine": (f"br({name}):say_line",),
			"review_sayAll": (f"br({name}):say_below",),
		}
	})

class InputGesture(_BrailleDisplayGesture, _BrailleInputGesture):
	source = BrailleDisplayDriver.name

	def __init__ (self, model, command, argument):
		super().__init__()
		self.model = model
		self.id = command.lower()
		if command == "ROUTE":
			setattr(self, "cellIndexes", [argument, argument]) if hasattr(self, "_set_routingIndex") else setattr(self, "routingIndex", argument)

