# Old SPUR v3.0 compared with Skip's SPUR

Notes on what the 1987-88 version of The Land of SPUR (v3.0, by Greg W.
Davis) has that Skip's later version doesn't, and what changed between them.

- **Old version:** the `spur/` files in the TADA project library. They are not
  in this repository.
- **Skip's version:** `SPUR-code/`, on both the `master` and `skip` branches.

Prices are in gold, as in the original source. TADA itself uses silver.

## Only in the old version

| Feature | What it does | Old file |
| --- | --- | --- |
| Inn | Rest for 100 gold: gain up to 14 hit points, strength becomes 25, and your play time for the session ends. It also sells food and drink. | `SPUR.INNS.S` |
| Healer's Den | Heals for 25 gold per hit point, up to 25 hit points per player level. | `SPUR.INNS.S` |
| Smithy in the dungeon | Buys and sells weapons, sells armor and shields. | `SPUR.INNS.S` |
| Wizard's Lair in the dungeon | Sells spells without a trip back to the Shoppe. | `SPUR.INNS.S` |
| IN and OUT commands | Enter the places above, or step through a hole to a room on another level. | `SPUR.MAIN.S` |
| Player-run guilds | A player holding a STAFF weapon founds and names a guild, with the Dungeon Master's approval. | `GUILD.MAIN.S`, `GUILDMASTER.S` |
| Nine deities | PRAY asks which deity. The right one depends on your race. | `SPUR.SUB.S` |
| Books that teach spells | Reading certain books adds a spell. See below. | `SPUR.SUB.S`, `SPUR.BOOKS` |
| Confusion | If wisdom plus intelligence is under 10, the exits are not shown. | `SPUR.MAIN.S` |
| Sysop pranks | Pressing a button on the BBS computer sends the caller a random monster, or a nymph who takes their armor, shield and a weapon. | `SPUR.MAIN.S` |
| Scatter Players, Room Clone | Sysop tools that move idle players to random rooms, and copy rooms. | `SPUR.UTIL.S` |

### Where the hidden places are

Each old room has a "room command" number (`rc`) that says what is special
about it. Skip's version uses only 1 (up) and 2 (down). The old one also has
3 (in), 4 (out) and these:

| Place | `rc` | Rooms in the old maps |
| --- | --- | --- |
| Teleport trap | 5 | Level 1: rooms 32, 41, 50, 94, 114. Level 4: room 104 |
| Wizard's Lair | 6 | Level 1: room 100. Level 3: room 60 |
| Inn | 7 | None |
| Smithy | 8 | Level 3: room 1 |
| Healer | 9 | Level 1: room 13. Level 3: rooms 8, 50, 81 |

The inn is finished code, but no room in these map files leads to it. Porting
it means choosing where players find it.

Level 4 also has five holes (rooms 27, 64, 68, 70, 77) that lead IN to a maze
on level 5.

### Books that teach spells

11 of the 25 old books teach a spell. Four of them are placed in rooms:

| Item | Book | Teaches | Where |
| --- | --- | --- | --- |
| 100 | Spell of Strength | Well-Being | Level 1, room 13 (Cavern Head) |
| 65 | Spells of Endurance | Endurance | Level 3, room 22 (Foot of Mountain) |
| 63 | The Killing Spells | Kill | Level 3, room 60 (Center of Cavern) |
| 64 | The Spell of Healing | Healing | Level 3, room 75 (Side of Mountain) |

The other seven are in the item list, but not in any room on the old maps:

| Item | Book | Teaches |
| --- | --- | --- |
| 84 | Spell of Endurance | Endurance |
| 85 | Spell of Flee | Elevator Up |
| 86 | Spell of ESP | ESP |
| 87 | Spell of Healing | Healing |
| 88 | Spell of ???? | Destroyer |
| 89 | Spell of Knowledge | Knowledge |
| 90 | Spell of Toughness | Well-Being |

How reading works (`read.bk` and `bk.spell` in `SPUR.SUB.S`):

1. The book's text is shown. If your wisdom is under 10, it goes up by 1.
2. You learn the spell if your intelligence is at least 6 and you know fewer
   than 10 spells. Otherwise you learn nothing.
3. Either way the book vanishes, so you get one try.

In `SPUR.BOOKS`, each book's first line ends with the number of the spell it
teaches, or 0 for none. A few hint books leave the number off.

### How the old guilds worked

- A guild holds at most 10 members. Players apply with a written plea, and the
  guildmaster accepts or declines.
- The guildmaster can view members' belongings, move gold and gear between
  members, give them spells, and cast them out.
- Giving spells costs guild points. A new guild starts with 3 points, each new
  member adds 5, and more cost 100 gold each.
- If the guildmaster dies or resigns, the guild is dissolved. A member who dies
  is cast out.

### How the deities worked

The deities, in race-number order: Odin, Ogrian, Flandal, Solonor, Arvoreen,
Silmarilian, Clanggedin, Bahgtru, Tolkien.

- Praying to the wrong deity costs 3 intelligence. Praying too often costs 5
  hit points.
- About half of prayers get no answer. Most of the rest add 3 to one statistic.
- Rarely, you get a wish: teleport to the Shoppe, or be healed. The healing
  wish adds only 3 hit points in the code.

## In both, but different

| Topic | Old version | Skip's version |
| --- | --- | --- |
| Guilds | Founded and run by players | Three fixed guilds (Claw, Sword, Iron Fist) with a headquarters and shared storage |
| PRAY | Nine deities | One dungeon spirit that helps when you are in need, and can kill you if pestered |
| Resting | The inn | REST command: costs 4 minutes, gives small gains |
| Teleport trap | Sends you to a set room, often on another level | Moves you within the same level |
| Winning | Defeat SPUR, then meet a goal the sysop sets (gold, an item, or both). You can start again with SPUR one level deeper. | Slay the King of the Wraiths, then carry the Holy Grail and Tut's treasure |
| Dueling | Any offline player in your room, with no civilian or outlaw rules | Civilian, outlaw and guild rules, honor, and AUTODUEL |
| Allies | May join when you log out | Approach after fights, ask for pay, and take positions |
| Gaining a level | Every 1,000 experience points; hit points are multiplied by the new level | Needs more experience each level; hit points are not multiplied |
| Classes and races | Alchemist, Gnome, Halfling | Wizard, Pixie, Gnome in those same slots |
| Carrying limits | 15 items, 6 weapons, 10 rations, 10 spells | Item and ration limits depend on race; most classes hold 6 spells |

## Only in Skip's version

- **Places:** the bar and its characters, elevator, pawn shop, locker, school,
  Olly's ammo shop, the ship, and the space level.
- **Commands:** ORDER, GIVE, LURK, LOOT, TRACK, MOUNT, DIG and QUOTE.
- **Rules:** honor, poison and disease, ammunition, surprise, monster size and
  alignment, and the Wraith storyline.

## Different game data

These are examples, not full lists.

- **Spells only in the old list:** Healing, Poison, four grades of Thief
  Repellent, and Mystic Wings.
- **Weapons only in the old list:** Ginsu Knife, Water Pistol, Catapult, Shadow
  Staff, Blood Axe, Ice Dagger.
- **Monsters only in the old list:** a large orc family (Orc King, Orcmage,
  Orcan Archmage), Kraken, Phoenix, Archmage, Asmodeus, and colored dragons.
- **Skip's additions:** the Storm weapons, Excalibur, Light Sabre, King Tut,
  Saruman, sea creatures and space monsters.

## What was not checked

- Skip's bar, ship and utility files were searched for these features by name,
  not read line by line. The bar and ship entries come from
  `SPUR-code/00readme.txt`.
- The compressed `.shk` archives in the old files were not opened, so they may
  hold more.
- Nothing was run. This comes from reading the code and decoding the map files.
