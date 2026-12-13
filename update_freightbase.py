"""FreightBase: авторизация и просмотр ставок. Запуск рядом с manage.py."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parent
PATCH = b'''eNrFPGmPHMd1f6WzgjCzzu5sd/XN7K6RSLIjQJYEmgpgiMSgzt025/J0D5cMRUCiZDuB5DgOBNuwkTiGA+RDvtCyGdHUBfgX
9PwF/5K8V9X39Owh0c6SOzvdXfX61at3V726v/ONpUxOTrMX/46m8iCVWZbMTtLR4t7ONevNHU65VE4UcS/wuU/ggtBYSs4D
n9KAKC8gQvmEKq484dtRpIjNfB5LIgObRWxnz9rxPebJkASeCiLJfCED6dvwE4rAiwLHoTwmkjHb90VIbely22Yh92kY8YAC
eIDx5puRu2fh744FP4MlzWQ6opzLNB1dx4u/1d+/lQgxkWd0KQd7N2c7t6CnEzp7lv7YuTl75bVvvvzq+I3rr1hHBZBrk/lJ
MhuUj66/9OLL11964Ua7jTIkwovxJEkz0/y1N25saV/C3Ll1C1DY0TcPMjldTPQ3BpQenWbTiSZxEEgR+MrlzAUCOKHnRpRR
31WhIC7j3OVeRKQDxGaUhj4l0C7k0pMR0DlyXCSxsmWgmMeli7RVhMRKUaIiFVDpCSZtolzhuYT4jLtxEIgolI6npBSMxsyn
msROAIQKChKXP/eftxJlrVK5HCXpmK6yUznLEg7jENbzDwoau/aehb+tnvhzqObLqTWV2elcHN3cWczT7OaORXmWzGdwDcBX
y0mDavNVNkCwOxaf0DSFJmJfTeRd64Qu9olFJ8nJbD8BSqb7HPCQy5s7xzdnVs8PgObpUo2z+W0505j2tTpMF3RWvWtG7zC6
3M/kXcDy+P59M2z8mNGptB48ODzA9lveeMhWWTavobFsZsHvPoxpkszk/gRZSN9JpwA+/7f1+/kf1g/zJ4cHpmcP3MMDJOBx
SWYCZCabEyRnAubIzEYvw5lrsZwv5kppDq7ZT8VhJCgIuR9T5Uga2w4TDvFc5sQ+EY6IbZcgp4HoS5eByMZO5No8FLYvIl9o
9hNM0FBF3I2E59h+AMzn+B6xRQR/FHCyEJTZoByUHXpOEFLPs4krbZcx5fFQs5+/Z5XMZ5huKb+3koAqp7OxFEkGIzyk1ulS
qg3WKYfGlxKuOyxUTsRimUzp8h7Q/jCpHiqaWoruLyarFB8cJMdW/mH+ef7b/FH+Uf5k/XD9gbV+B6bp8/xJ/mn+OX5ff3B4
QI87hIchEG/PIjCMncNM4ONkxicrIQskD4pLMx1jIwSpnoiBdZZkp5aQGU0mYxjXUWdc5snAWi0E9u1pYZ4MAMZE9rcwT5A2
hweAH3wsjy/gGHmXn9LZiRxXmq/mG4fD3MH/yI2I7wcOC0MCqtv1/Mhn1Av9MPYD5sbE80NHkCh0aezbMeeEhk4cBsg3wrY9
KcAORC5hsSuJkvAlCpmkgiufhSqWTgw/bizjKIocFRJCbebFwJGBH2m+AaPgIc1FcqerNb67SrNE3dvnc9AVs2yfyexMgjrY
1CPWlO27yACnznH+i/W767dhot+3gAUe5Z+s/2X98PAAnlyZL9sE/PNwZ/7UoNvhycMDIEipOUIwnkAjeAz6xEJkgDmtFnYp
9gGW0Lx7X7cZSaUksOkdOUbmegs/rg3EaDr6zkBrQ2SjRnO1nE/HfLVcyhm/Nyq/9LXM5pdrpzFt3n8WQtWelO2i1W63XcC6
8K4sZk33AvV9wzfwpGszEnkkdriSAQUtDPabRSIWyo7RdwKfwQ2ZiMDiR7bwXdsOiK1iLiJla/cLnAife47DuK+cEPQwOAZu
4FFOqfB8RT3HJVII5lAR2BGIri2oL6Ex96A95VrIiFtY+HNmoBjGmNMJX8H4YCaKibjQNHUdrJoCnu+Ergv42DwOaUgdAupC
APauigLKnJBw3wvBJwodj9kk5IyKWEkHLFKkhELsd0IlbNA6XLEgBNdURlSC20PiOBLMBYg+WLLAjePADkIvjlzHc0Mhgcw+
DWxBPE2B4BLmqXQ5gVCOXTfumIkYfNHY7fGWSthfmcOb5NzO381W27m7Davk7QvmEx0eEIrlyYbVsFXohaEUHgPvkwEHO+CO
KseBCEEp34dr6riObfux69o+eBzCAxvAwbhA+CD1dEqYMZgqQl0HPN0gtn0XDJCESMEDZxeshEtcInwHREcyArPKQGiiGOyV
T33H5l/Z22iMrlbpBopKJmBNxgu6pNN0NJmDLIw5eL3Q4Ov11RHot20t34IXgTqcC1R8TeZ5pg4NXH6+fnuLGwPWgkTP0o1p
EGw7OzYabefGFqQrK1pNZSRy2mFLO5LgxkgGcRRwCESoDg0C23dYAC5KAJd+7AmHRaBhQX0GxI1sh1CItJgLiiUkyJagOiNg
6hBag4ZRoJBIRAJoIz0/tj0f4mdPgO8igzhkKnCFyyEQIzYFb8cDPf/V2bIe3Z/LDzZss35/C+MA9iQofLHjS0iPjqU3RUOb
/sVt4H8TJ72TP958dz9trD9+bF1JbM99dYcAvR6WZr4/n+TUc3qO5NSNzpGcJqQvITknyayWFxAHaocQHTIJ1plTHxx3ym0v
BIGIuRtwzyWcSpCeUIagwSOwtGHAwkj5EQMTjPJixzYaAPBSIMLktuKgrjlzpLQlChzEjRHF7gH4N4IKySCa8CGGCCgNXUal
lpfS0uK03AUfX6TWoEqvGEMFjxgM/raVJdlEwi3gqO/DxP7e+tPbH1r5L+Hr72B+McZ7kj/NH5kZNl1a/YsoQt9sRRucLoWV
nlIxP4PY3pre3aerbG5Ns30fxC/N7k0ktJrSu/tnichOr4GQLOW0SF1sQNpnc3HPWux7VW4DgpKqxamHoYpnBMMMI//I0lz6
8fpdE6oiw36eP9Uhi4FQGCf0LeVyOV9qZ39RAaUTucws/bkv0JVdAt7LuUZb38XX/TtK4bv57zEi0nHwB5Z+j85hjKz8V+u3
4eqj/DEI6Qdw77GF7ZC2+WdW/sTKv8gf6SafrD8YHR4s2gpka7aoyopsy+gcJrPFKrOyewtE9zQRQs4AfUzZYE5HJ3OsO3Sy
wksQcbxj5LuCMAEdPKlVIWCxr29BR7iAW2UOCOnwy3JQhwe60XEHkRYY5BkgZBFeWoloASuRbNxpIKqnq3w00g/eElLR1SS7
NhjoIVjIaHwOsgoC3QaEyjFZSqGbqDlfpVcY7wKenM2XAsf7q3rarjhi4NJyWmqAhgaN64IGjTudQZkAMdtvtCgHV2OyJflW
2DrrbB98Si00Jcd2sm5Vpg2/msi5/NtVCBcpyvkqe6aacraaTJq67tz3L9GAoF0dF+qq4eTYksQQ+UCU6Ec0Bv8jZBEjBLDx
PCL9QIGa9ZXwWSwgqnJVyDwX1C5xHUkjrpU2920hqOsTBXpb2p5wA8VVQCRxheShL0js28QPQU87nHHHC0XkBOCmu47wI0kr
pf1MMzYgLEa5Y6rgSnka4wignXzWvtJDLTZP1u+dl5fRKffwSzkMVzDeyBPy7mK+zDpurwAPVRLwSYEjQ+66EHvFgkfK9twA
XNcoCCRMd8SpgtAbQiriEBlHHnEhWKaxwsB4B6w35U7MHcV8jxNchYiECqUXhLHNfRKCSYcIz4sJFyyO7dC2vVgR4HFMCsbG
jGNi21jxrqndJEo/hxcelGaDo0H+04P8w8YcrN/Xxn79o/wpOJJfaEfyIXhJoEPMWsTA0GdgacANt6lDu0GDY3qalH7lpiPX
aLTdkWs02u7ItSCVjtyVdBRCSKZ9/BCGNoQpPpUOxCvgZoWB57FQRRGVduzKyJXSj5VLfAkcwEMZiUgRR7gQP/mBo6NzR6ow
ZjG1I+bEMWMhsIDDOHp7PiMcFEUglE8ZJ3YUOMgoNBB+HAjuOAEw01+SH3RKv48bDHX6uaFBuW3cUDQ5nxuKRudzQ9HofG6o
IH05bgB7Jauk3XxZs0OIk+pH4KI7AZXUCWxFhBe5ILfEDkF+ORcUTBblAVwxcNeF8oAjQOlLSZRO8RPmgyWTKo4493wIsUH6
Qz+WXihtRmImAwlPJXj9LuexF4O14S7zwjBw48gvFn+dGOIqu1CThyn4F7MTnSOen42a2cZsntHJW2oypxlac5pdI2ASrKJl
kcka9WeeC6iHbAlvmNLJ5LjTLT1NFotkdjLGOHKEHykCh4CzCx/YkMLj5ThN/lGO8AMaHmxthS7SCD9MwgctV2+7+Rl8IhYY
5x5sf2vdrpVA0iPbEhr3JQybwBe3jXnMMHrOoPuYTejstvbEJuhlz+cLOdNhg5G4mzvgN0Jwoj3H3+af5Y8xHoBA5TMdI4AP
hsHDU4gQHkFE8TR/jL7Zf0HrR+vvrx9az3UGpyNya9MEy3uysMBoZWES9cThSMuIHDQJ5q4rA2uIi1KDcnK/uiqXGqzuvf6F
ig0u0e2BCEstQsV6cYM59PM0M3xa/C0ANVsAdcdnRRr9dJ5wmI4kBXG9V0DbNoE9CqWC+ZeZPK1hn2uO5YqT1vQGTSRxKkF/
QRTtaPerJ9TABvv6QR1p6JtsfrcRSzl1lJFKmMUkuzcuEL0t75lASkclW5/WnDNfZOmobAd01a+ToiFnx33hlUG1HWRte9tx
/h8gBCAKQO9H19oMVHbROeUOt9YPexWcCd2M+4noTlJMhrR3QODWh/0p2AOM/MBCFhseWu5rke5qWZQ0q3YMOdRTStoSYgkC
HkRgO7ZkEAdEQeR5DviGzMa9QOhHEEZUHEse+J5yHAIdmFb4O4LbgQNtIhZDfIR2gztB7DqcOKELEYoSwvZIxBT3PEqZgwtX
RCobXEsegGNarguj4OOipCW+S2cnc60jlwkb4TaW0XQOBjO1jNRY3wQzuNiz3oAAuvTNobeDK8uaOJbZYHQDhzrEzxdoKnev
meARonILiTDWabIxZhjGdCbGJhgcpnKiyqb4YwTROgL5uwOaWg63eBe71l9bg68v6Ik8cgZ1d/2Szd5m09Fu3W4p0wXECxKa
IgYjPknQO4JXDw0Gjba6AQxTLrPr0jhC6bAEsFe8ErHBsR2V63VdT/J59xuI7fPui04bESogYDvS1B3N2XcR+qh0neAeDEE3
GexZZZB/NECCVjH/JrjRCc5YOqJCDPXkVYBxgFrcB3w+ncoll4Pdi8mC2aahHueedX9QJlIG16wat0GFDdxtowcPkTLwwJD2
weVpe7m52EB1c/Zx89TubjFZ/fBe+t6KToZdbuiyYcchBKDaYq3SMS5L4UIwAfAd1sd04bjMy2juT1dgDpGQY9Dv8zMpNgQB
H57LFjN5NuiOpEAcdChYRz3WITb+CgPe2N7XHbBnu7ttrHEzXDU+GMKN5Up2WqT0jhw+I6yKSKKLF7HtzYkomR5mcDabgyLS
imt8BqZBjkGNL+bJrGCo5lxcRUhx8BlV6giH/ewkc9v0GrDNGViC4j6y3uyn2Fje5XIyLmI4EIhzm5XhEDTc3H9X9aRimsyu
6f7jxsSkYxjkYPdW3RP319xOZgL31wwHjaaoImp1WV4VaQe4qtdn9FW1VoVXrR0meKPY0zVoTmBJmBFdgDsnKnZSxbDvI1oP
alZq90S8TYLJYF5EnPguE1Z2X3XJ1903QB8AJBhNevSmc6v5anwturHwTgTWeYcO4TVXpCuGRneIkS/89iFzoXxhv/Pk+lKA
tO7dBgn/GW/hFWDcNCv9hF6HIZXZG4urq0TMZKJO7mibS8jcRON0KYkrFGo9nht0mSj1Ohj3wgVqDxBHoJ0mzwFamL3W/UoJ
ZTkdZxocKCWYYLA2Oj2LcfXtr6KX/h8UUSnte9WeujeHbSnXoHSKytwCdTRsS37dwtzq00ONn2FbU+je+o6G3NIb9TOdrhib
B2b0u7u3LhQ2HNkRfvSJGxrKZHbS41xu0QSTLvOVPyZgbTi0nY5FQFsqkGKJ/tb5kvuCSYekwwLPveI1Pb1wEhcUBq8V34Fh
rQNUfQfIl+ab0YIHvWqw8+pX5z1vxxdcEuMuPQvEAYv8F5ZOXz+Bz6frd5HjTZbDxp3Htl8FK0VNxwt1buxcqSUeblzAj67c
IseP57PJvXG9u28pcJfimM2zU+31bcqsHkGdmAIJA48DyyMgsn0Hcwrr9/ViMlx8olMKT9Y/xvXhxxD1PtYZho/zp/mTwRaI
Xc8KDciRdY771OGgFrA2J+ntsTAmwwuFxgTK12riQqnR6+b40WsxL1Dvul9/t0toM917G5dd7DdfXrS3O85XFEq0pJtddK4F
JuHoqEH5Lyl4g/xn+aP8d+u31+8CV5nFuZfQ8xvsfkmAhVY4T5P1uB4YVWJwDCEieXBJMhl4e1eWm6uCd1zij2z7yv2qPIBJ
UpALADTJWQ/t1/nnVbpLT8/gmflkfouTCmk2ma+263deTuDC6Lg04fqB2c85LEqcwDUpW/Z4GB2y1ikBIxWtHJt2tYsUG4lA
4VMimU9cl9iBq1QYKxFTD5dSAsFi1xEQ9VE/9Jjr0BAaRDL2XXgeMILlNjsxIX7EuQq553oiFg5nsaQuc4UXxkxyRmLPA+Cu
LWPBqB/FgRsHZreWx3hQLuTb56XY7iTyrMqwoe2Z/QPc2cOvQCz8fnOmO4/KRiYpV9Y7mcoOPUEdqu9ZWPX3omYiDbO5oF7u
oESbOxyA+i7MoS4UfAV4AHsA9ceI3xDmz7iCp/OpiQKNTQQvFn8bkEpuP4QA+tri9jF6Bm00KqD1TOsRHZlxjZqI7G2sLm6q
0xK1HmNWI+oXVUebiNae4lfA+RUE8gIC2cS4s6G2Rnhz32KNLy7mxb34lnHuvuH5L4/zSwUg7LWJ9WZZU414b3FIhbuLSWW3
F/ciJP8KSL8IEF5TahPfZuFejWmnNqzGEdw4/O3jhyo6eCYM8QqAe0GD6+GMzi7fmjM29oJXmFfB4ybmdUz1FRC/Du1MIPuy
BrV34fp+hfXm+lqNNcie52/F2gR1zwTrl+5ux7q5R6WFdXvTSY01cIjvbNEauJCwVyvsCsMyVzYuwbe3BjfFX69FFJHsBnjM
VDetwKYuLtPZAOFWxxJqo1KaQlsqj7s2dTiNAgmWzlW24wfcDjxPcBeMWkwkZVHowl3cqSDdOFQhU9L1AyfQ1au+LaPIZwrr
RmxbOiHxqRe6zHfskFPFobVLoKcXCsZjx3c5JWBSbV/YuCFZNPe0GVMIeGbJVJZGDa8xlWLU3+aylBnRCa7BJrwyl4Wd2rNe
0PGB+f6GTsuZ7y/qkLT8XrJTVYOktwt6er+gvvbxOq5CxDYTDuuvZdjSmuyqtv2goRfNpJvWJU9Cw1fnM9nMSuOa9vdWcnkv
lVlPesfEpzqfqxI5EWbxHAMxfYmRmPaWtDiMxlN49Ug/SU3BDXaZ0tm9cTaHSFXeasLOVkvojXn64e6ohQf4ikA+jhEuDlIM
v1ZhsttFXu8rupthESTVA9izvva122cYTDaHUjRDH7LxxlbnqlsDSUwcFW6nCega0agZJlCmk2G+iDKdWKmiU7GdcXxb3usJ
pxDVZNZcyMAfvYoOOMBgaJZBiKptaj1Vu1veZfYvpD3v2QJxgOS6XwN+UO59GOwOOy+Rk+o1hjt1oNjcdjM45736r96XcxWo
uL/gYqjYqgdqkoKHn9EZl0Pdbk8rhd2LkcyWClXJcPC8GD0/HT3/ncHupcCz+XxyHvhB/mH+aICzZe7ooGiAm/zXDwedpQHN
UmWef2gIBDERm6dGOewZGM34puD6kVlGGJp9JRvM2gZi3nNk/jSsnEljFleNd7THbZio6WB3h9/BqbFx7EjnFBs39qzGRbWf
omhWXDUw6c6BwaV2nLdg8uagcMYGtzB/hcBbedqOhhqUb25nurWOKyB2TGVxQIqxlWYb+U4UKdyyazsshpgQrBgEd37oe7Hn
O0qAjfSlCKlHPEIpHggRhTGPXB5Q6TjEdsKrB37LYhEbFbR2DIqgr+q4lCNci1sYO1D0el0up0mawq0X5SyRot1plSXgGgm5
wADbrFqZbvUJMN9K7nZf1WtoG0FkZXSbSx+9x8sMO+8pZ/jmDv67bpbBLYo19otJwpNMpyH+xprJMwsEaZIUWFfrsVZR2WFl
c8skKixMu44MwKZFWiznekFXO0zGGhU73UEO4d5YrWa8+Iq2pvi6aa+mNOOnOnFq9skvZTqfgEiO9YOWnOk7WimmC/CEtGbU
S6Jdhfic9W1cGLYW1eyl1nQFg5nNM8T8TiKALGC2gF2EpdekTe4drVqZ6httWJRhiWO19q7fQgEGAt54Wq7M92f4sFurS5FZ
NSW5GwtDwJwJJs93+/QpuNigODeZtb2KjDJ6LkH/qvSvBhYQwjwFbWd8ryoXPTMLxcY1vnbhS/pI0zrBpxfEprxW1EcDrUCN
jLVHv1s5SiZDM5GpdmSyYR9xtYkwaYLhQG+tAY0Pis3sIWhptE7ZxtH2+UViVWl6pJPBAie4nkBNh/JZ235033UxTbeA7Xbc
whV1q+esF6pklvX6a9++ocXdauQLUxycid5AhmeYhbRw5SO1zOlXPfxUcQzK50ai8oLBaS1hVF7tmjUUyqBuAFOHTn6bltWs
mwI+w7XffOkG8uzfv/S3L+Lf116/8fJrr357sKunqAa4KVf4HGi3Yvr5sG66Zw3r0KgRtexeJBDb5qRlMafJydJEAQe2bUdm
fattQONAukr4YCMdz2dCRVgwLuNQH9vlEBoTj4F1JZIEvuPQkASuZxMBEaqAODJwtxlQwaokaIWEsUOo9YtFIrPeBhYE6JDy
UzmlY7MhoBy9kTaYQWyjBVY7XMMBCj5OgV46AqVWLh6twG05GbZgoS2fmVKIEZ0ktBQa1NFthXTO4lgh9ojBfFnsOjGqtQga
agv7rXK8w3rko+pmvWcC/U/wfxKtZ96sX1UPzrYdMqb6YAW98UwlS3Ab8YVg1O6OJ3J2Ag2bK+xFWt90tsOic3Wq0iwBngZF
CMM4xY1sMwH0XNabhYq4zGz8LsPYxiiur2av3wNxmA2bE7hn9TUZ4Ubs3VtbyzU8261qMwpetGXguyG4bY7rMeBFwlRoMxrF
JIhxf60ThoQ4rog8ySjW6rhODGwYBr6yHRnIJi9eqYT6w+IkrHfzL6z84/xR/gUuQa3/ef2T/LPLFVDjQUvnQSmqlw8Xx/lv
9DlM63/KH+d/wNWvH65/sn6oN6P/oeimV8Sf4AZ1CF8sDeaR2bD+yFr/CE/vsvLfY3ddH/1R/iR/PMKavU9w/ewJwPgUHn6m
f3FJzdS7IkBcc8OihIe4NAXAddXzU0tvfP8Ui4BN5XjRBguJ3tW1zVesGr3wDJ3GnAslaGz7ng2eOiUy4sTBvdRO7PNYcOY7
VOJJODGVAbN5rA9TCRixeQQay/dbKzebZezTTBeXb1aln+q9L/iorL8piiyp0JYLmOLXZjo16atC9Kf5k3q3ef6fQKd3zATi
wqWeFlz4+2z9fv6ptX4PSZh/un6/teO8LM0x5y301svrau5GRXtrI7vB1HhDNba/Qmxhlh/3cQDihs+Qw4CJ8v/F2dZF7X/8
n2IQMAx965E5heu30Phj3J5Rr2YWwP74yZ4FQ35oFnCtoqbi87pU9O2aKKPmeUH5z/Dd8JoKq490DRv0B+Zc/wBRR1Z/glX3
mr8/Q/hPG8eW4XLxe2VZTf6o5k14QZPHIDiY4bmfSO8mgZsnAxRtGiyQ/7fGHIXjh3oKgVpP9EB/Z+otH+qF6d+CzAIu0PLH
KL4oJz+syXOtnuBVXTUxZfu2mTq0OsWr0fBsw3qSYCFN2VAXPCRF4QJCQD5aNcsfqpMHWuPNKJvI/WIlNrmjC1X0vXYLy7QD
vJOFZrHDDOXj2Bygdnqc/wJooEsLzTjx/Di4rR/9GtTdp/Dv0R5Wb/TlGTpHohX9fm6OIdSke4KnO+ADrP7Fb+blKAlmenHI
WC3dpZiuoG6f9Ia3RtUBl/UBbPo+nc5Xs2yjpG6jXTpfgQNQPUG0mrQHKheU2WS9BV1mCcVyrHPYqaFCfm7u5J+3q1IMldoU
3VIQWLQWx5ejv6jIrOkLf3Hyj9vHBNRl3ZdR8xv13E3/0o5j4Sjm2G4sWWyHXMTc5ZIJphwRS7D2zImIUl7sBSoKwNwrJmlE
KfMoC52t+r1xlKpTHj7SLSerS1Wro3B0OanJmwO7g2z1Fsqn09ZhpybAx5MXtCaezc+WdNEqMEMbC9oSj9TUWqKlRd/W+uxR
/lQzgzlXxOwP+XFvKX5dUmZtlq5hlRkO9pxj2/QJEF1a1BW5DVpcPPTqyACLLhNqar5wxD+vjIxW+/3jAIQatXFbEKurgK+E
WHWySxuv3xRHumzHKlvS9LSDVluFXob5uwtHzZxkzGkobC4jh/oesDa4tRT8U98T0pXo4Lq+jFjgRm7oOIESNshHIFQMji44
uerLurGNcyOsP733U7g0UZEpXbycH0u3Hvhby0Bx+kt7FqsVs14BO/7TD/7V6uz3NLRvnQbklsdgnD+U0pkWtYFdzs/wpCLb
YvMlbrCGcA2iK2EtMg2vmGNU35pTihw/2pNiVaqSm5ZDNp/sT8V+oNEyss/A6brdPG1H1GWcuvTTajtr980LNdYia3QTPc5B
tX5xZNYdMWdS3RjgtIMfUhsPAG7O0cEJ0oilbNkpkz4QojoTxrB1ye2VLTsQk9qLMsn6ghyHp6SeHL88Q8w4k58ZDxIP0tHW
rX2o2SkxGhmclILuBrK24NU7CjeneLTNyymjj0I8N2xu7zkKlzjHU292LX1onbirDhuoX7UR9Tz4P4DrIwM='''


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Проверить файлы без установки')
    args = parser.parse_args()
    if not (ROOT / 'manage.py').is_file() or not (ROOT / 'FreightDBase').is_dir():
        sys.exit('Положите скрипт в папку FreightBase рядом с manage.py.')
    changes = {}
    conflicts = []
    for name, (before, after, edits) in json.loads(zlib.decompress(base64.b64decode(PATCH))).items():
        path = ROOT / name
        if path.resolve() != path:
            sys.exit('Недопустимый путь: ' + name)
        raw = path.read_bytes() if path.exists() else None
        old = raw.replace(b'\r\n', b'\n') if raw is not None else None
        if digest(old) == after:
            continue
        if digest(old) != before:
            conflicts.append(name)
            continue
        lines = (old or b'').decode().splitlines(True)
        for start, end, replacement in reversed(edits):
            lines[start:end] = [replacement]
        data = ''.join(lines).encode() if after else None
        if digest(data) != after:
            sys.exit('Ошибка проверки обновления: ' + name)
        if data and raw and b'\r\n' in raw:
            data = data.replace(b'\n', b'\r\n')
        changes[path] = data
    if conflicts:
        sys.exit('Файлы отличаются от исходной версии. Ничего не изменено:\n' + '\n'.join(conflicts))
    print('Файлов для обновления:', len(changes), flush=True)
    if args.check:
        return

    def manage(*params):
        subprocess.run([sys.executable, 'manage.py', *params], cwd=ROOT, check=True)

    manage('check')
    if changes:
        backup = Path(tempfile.mkdtemp(prefix='FreightBase-backup-', dir=ROOT.parent))
        print('Резервная копия исходного кода:', backup, flush=True)
        for path in changes:
            if path.exists():
                dest = backup / path.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        try:
            for path, data in changes.items():
                if data is None:
                    path.unlink()
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            manage('check')
        except BaseException:
            for path in changes:
                saved = backup / path.relative_to(ROOT)
                if saved.exists():
                    shutil.copy2(saved, path)
                else:
                    path.unlink(missing_ok=True)
            raise
    manage('migrate', 'rates', '--noinput')
    print('Готово. Назначьте пользователям группы logist или commerce в /admin/.')


if __name__ == '__main__':
    main()
