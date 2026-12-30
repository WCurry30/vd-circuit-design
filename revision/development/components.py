"""Post-hoc requirement strata, paired component scores and fixed-candidate bonus audit."""
from archive import FINAL, read, write, MODELS
from collections import Counter, defaultdict
from statistics import mean
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments/scripts'))
from component50 import score_candidate

# Primary part by the role in the request. Other models mentioned do not change the group.
MAIN = dict(enumerate('Arduino_Nano_Every XIAO-RP2040-DIP OPA1622 BNO08X - TPS63030DSK MDBT50Q-1MV2 RFM95W-915S2 ESP-12F MAX3078E AT24CS01-SSHM nRF54L05_1 MAX3485 Q_NMOS_GDS ESP32-DEVKITC-32D TB6612FNG XIAO-RP2040-DIP Arduino_Nano_Every GL823K J27H002 NE555DR HT42B534-2 WeMos_D1_mini LM7812_TO220 ATtiny1604-SS PN2222A Teensy4.1 LSM6DS3 TLC555xD LM5164DDA'.split(),1))


class ZeroSemantic:
    def semantic_prm_score(self,*args): return 0
