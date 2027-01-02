# Alpha Testing: What Needs Trying

Thanks for helping test Totally Awesome Dungeon Adventure! TADA has about
5,000 automatic tests, but they each check one small thing. What it hasn't
had is enough real adventurers: people who make a character, wander off,
get lost, get robbed, get killed, and tell us what that was like.

This page lists what needs trying, so you can pick something that sounds
fun. You don't have to do it all, or in order. One item, tried properly and
reported, is a real help, and "it worked" is worth telling us too: that's how
an item comes off this list. So is "it worked, but I was confused" or "it
worked, but it wasn't any fun".

## Before you start

- **Getting in.** Download the client for Linux, macOS or Windows from the
  [Releases page](https://github.com/Pinacolada64/TADA/releases) (the
  newest `client-v` one), unzip it and run `tada-client`. It connects to the
  alpha server by itself. Type `new` to make a character, or `connect guest`
  to look around. Nothing a guest does is saved.
- **If it won't connect,** the server may be down for an update. Try again
  later, or tell us.
- **Keep a transcript.** Start the client with `--log` and it saves
  everything you see to a file. That's the best thing you can send us. The
  client on the Releases page (`client-v1.1`) also saves the password you
  choose while making a character, so take that out first. Newer ones leave
  passwords out, unless you type one before you're asked. If you open two clients on one computer,
  wait a few seconds between them, or they share one file.
- **Your character may not last.** This is an alpha. Characters may be
  changed or lost, so don't get too attached, and don't use a password you
  use anywhere else.
- **Stuck?** `help` lists the commands, `help <command>` explains one, and
  `helpstaff` asks whoever is on duty for a hand, or saves your question if
  nobody is.

Commands on this page look `like this`. Where a word is in `<angle
brackets>`, put your own in its place, without the brackets.

If you only have ten minutes, do N1 to N4. If you have an evening, do L1.

## Telling us what happened

Look at the [alpha tester bug log](ALPHA_TESTERS.md) and the
[issues page](https://github.com/Pinacolada64/TADA/issues) first, in case
somebody has seen it already. Then
[open a new issue](https://github.com/Pinacolada64/TADA/issues/new/choose).
You'll need a GitHub account, which is free. This is what to note:

    Test:       F1, first fight
    Result:     worked, failed, or partly
    When:       December 31, about 1:15 AM Pacific
    Character:  Robin, level 1 Human Druid, no guild
    Where:      CAVERN HEAD, room 13, level 1
    Client:     tada-client on Windows, 80 columns, color
    What I did, what I saw, what I expected

The room number is in square brackets after the room's name. The time lets
us find your visit in the server's log. Leave out anything that doesn't
matter for your test, and take out passwords and other players' private
messages before you post: anyone can read an issue.

## Your first ten minutes

This is the most useful section, and you can only be new once. Please say
where you were lost, bored or annoyed, even if nothing broke.

| Test | Try this | You should see |
|---|---|---|
| N1 | `connect guest`, then play for five minutes without asking anybody anything | the story, a list of first steps, and a Fighter with a sword already in hand. Tell us: did you know who you were, where you were, and what to do next? |
| N2 | `new`, and go through all 12 steps of making a character | each step says "Step 3 of 12" or similar, and nothing asks for something it hasn't explained |
| N3 | Close the client halfway through making a character, then connect and type `new` again with the same name | you have to start over (we know), but nothing is left behind in your way, such as your name being taken |
| N4 | In the first room, `look`, `get guide`, `read guide`, `inv` and `stat` | the Adventurer's Guide tells you something useful. Anybody can read it now. Other books still need an Intelligence of 6 |
| N5 | Make a new character and look at `stat` before you go anywhere | your starting weapon is already readied, unless it's a bow or a sling, which you're told needs ammunition first. After you log off and on again, you have to `ready` it yourself. Would you have noticed? |
| N6 | Make a character of a class and race you'd normally never pick, such as a Pixie Wizard or an Ogre Thief | impossible pairs are refused with a reason, and the others can get through a first fight |
| N7 | `quit`, then log back in | the same room, the same things in your pack, and the same silver |
| N8 | Play for a while with `prefs`, Expert Mode on, then off | on: short prompts and menus. Off: more explanation |

## Fighting and staying alive

| Test | Try this | You should see |
|---|---|---|
| F1 | From the first room go south, and fight the TROLL with `attack` | a fight you can follow, with the hits you take in red. Tell us your hit points before and after each round. At level 1, with 10 or more hit points, one turn can't kill you |
| F2 | The same fight, with nothing readied, then with your starting weapon | the weapon makes a difference you notice |
| F3 | `flee` from a fight, several times, with different characters | you usually get away, into a room you could have walked to |
| F4 | Lose a fight, on level 1 and then on another level | it's clear that you died, what killed you, and what you lost, and the game waits for a key. You wake up at the entrance on level 1, "confused but alive" |
| F5 | Write down your Strength, play for half an hour, and look again | tell us both numbers, and how many fights you had. It used to drop far too fast. Is it better, or now too easy? |
| F6 | Get hungry and thirsty: walk around without eating or drinking | warnings before it hurts, and `eat` and `drink` put it right |
| F7 | During a fight, try `use`, `cast`, `eat`, `drink` and `ready` | each one works or says why not, and the fight carries on |
| F8 | Win a fight with a friend in the same room, both of you attacking | you both get credit, and the monster dies only once |
| F9 | Come back to a room where you killed something | it's still dead for you, and still alive for a friend who hasn't fought it |
| F10 | Be a Thief or an Assassin, buy a rope in the General Store, and `tie` up a monster you're fighting | it's helpless until it breaks free. Tell us if that makes fights too easy, or just more fun |
| F11 | When you're weak or hurt, `rest`, and `eat` something | both give you Strength back, up to a point. A monster in the room won't let you rest, and resting makes you hungry |

## The Merchant Shoppe

Go `down` from the first room. New characters have 1,000 silver in hand,
2,000 in the bank and 3,000 in the bar.

| Test | Try this | You should see |
|---|---|---|
| S1 | Buy a weapon and some protection in the Armory, then `ready` and `wear` them | `stat` shows them, and the prices seemed fair for a beginner |
| S13 | In the Armory, answer "Buy it?" with a price a little below the one asked, and try again with a character who has more or less Charisma | the shopkeeper takes it, or answers with a price of his own. More Charisma gets better deals. He'll haggle over each item once a day |
| S2 | Buy food and drink in the General Store | the right price comes off your silver |
| S3 | Buy ammunition from Olly for a bow, and shoot until you run out | the count goes down, and you're told when it's empty |
| S4 | Deposit, withdraw and transfer at the Bank | the sums add up, and you can't take out more than you have |
| S5 | Sell something at the Pawn Shop, and have a friend buy it there | it's there for your friend, and gone from your pack |
| S6 | Learn a spell from the Wizard, then `cast` it, a lot | sometimes it fails. It should fail less often as you practice |
| S7 | `LOCKER`: put something in, log off, come back and take it out | your combination works and it's still there |
| S8 | `HEALER`, when you're hurt | you can buy back some or all of your hit points |
| S9 | `INN`, and rest there | you're warned that it ends your visit, and you're stronger when you come back. Only once a day |
| S12 | Stay in the `INN` for a few minutes | a bard, a grumpy dwarf or a traveler says something every minute or two, and it doesn't get in the way of typing |
| S10 | Meet a friend in the Inn or the Healer's Den | you see each other arrive and leave, `say` works there, and `look` shows the place and who's in it |
| S11 | Meet a friend in the Shoppe, a guild HQ or Jake's Stable, and use `say`, `pose` and `look` at the different menus | your friend sees them, and the menu asks you again |

## The Wall Bar & Grill

It's on level 1. From the first room: south, east, east, south three times,
west twice, north. There are monsters on the way.

| Test | Try this | You should see |
|---|---|---|
| B1 | Get there, walk around the map of the bar, and find everybody | it's clear how to move, where you are, and how to leave |
| B2 | Order something to eat from Skip, and a drink from whoever is behind the counter. The bartenders change with the time of day | it does you some good, and somebody has something to say |
| B3 | Borrow silver from Vinny, and pay it back | you owe a third more than you borrowed |
| B4 | Borrow from Vinny and don't pay it back. Keep playing for a few days | he sends somebody. Tell us if it felt like a story or like a bug |
| B5 | Gamble until you've lost what you came with | the winnings and losses are right |
| B6 | Hire a servant from Fat Olaf | `stat` lists them as an ally, and they come with you |
| B7 | Walk into Mundo, the bouncer, and say yes when he asks if you're looking for a fight | you're outside, and sore |
| B8 | Meet a friend in the bar, and try `say` and `pose`, also while ordering from somebody | you see what each other says and does, and you don't walk anywhere |

## Exploring

| Test | Try this | You should see |
|---|---|---|
| E1 | Walk level 1 for an hour, and draw your own map | every way out goes where you'd expect, and you can get back. Tell us about descriptions that don't match the exits |
| E2 | `examine` everything, and read every book you find | some things tell you more than `look` does |
| E3 | Find the way to other levels. There's a scrap of paper in the Labyrinth on level 1 (room 64) with a combination on it: `read` it, then try the Elevator in the Shoppe | the guard refuses you without it, and lets you through with it |
| E4 | Explore level 2, 3, 4 or 5 | we want to know how hard it is for your level, and anything that's empty or makes no sense |
| E5 | Meet the Dwarf, who wanders level 1 and steals silver | it's clear that you were robbed. Find him and beat him, and his whole hoard is yours |
| E6 | Meet a stranger on the road: a little girl, or a lady with a riddle. They're rare, so this takes some walking | your choice matters, and the story makes sense |
| E7 | Find Gollum's Cave on level 4, and `ask riddle` | he plays fair |
| E8 | Drop something, log off, and look for it later | tell us whether it's still there, and how much later it was |
| E9 | On level 1, `look` at the things the room descriptions mention, such as `look sign` or `look well` | most of them have something to say. Tell us which ones don't, and where. The Labyrinth is left bare on purpose |
| E10 | On level 1, `get` anything in a room's description that looks loose | some things can be taken. Not all of them are good for you |
| E11 | Explore for a while, then type `map #visited` | a map of the rooms you've been in. Does the story at the start make it clear how to find your way? |

### The dark chasm

New, so hardly anybody has tried it. The chasm is at the Cavern Ledge on level
1. From the first room: south, east twice, south twice. If somebody's rope is already
hanging there, it falls down a day after it was tied.

| Test | Try this | You should see |
|---|---|---|
| D1 | At the Cavern Ledge, `look chasm`, then try to go `down` with nothing to climb | you're told what you'd need |
| D2 | With a rope (100 silver in the General Store), `tie rope` and go `down` without a light | it's pitch black. You can't see what's there, or pick anything up |
| D3 | Buy a torch, or a lantern and some oil, in the General Store. `light` it at the bottom, and look around | there's somebody down there, holding something. We haven't decided what it opens yet: ideas are welcome |
| D4 | Let your light burn out, and `fill` a lantern | you're warned before it goes dark, and the lantern lights again |
| D5 | Take a friend down with `follow me`, with one light between you. You need to be in the same guild, and your friend needs Guild Follow on (`follow`) | you can both see by it. Whoever didn't light it has to `look` again |
| D6 | Find the other way out | a surprise, and a drink. You can't go back the way you came |
| D7 | Make a Pixie and `fly down`, then try `fly` in other places | no rope needed, and it reads as if you're flying. With friends or allies who can't fly, nobody gets down until there's a rope |

### The old mine

Also on level 1. The Control Room is east of the Tunnel, in the guild of the
Claw's territory. The Smoky Room is west of the Top Ledge.
From the bar's street door: south, west, south, west twice to the Smoky Room,
then south, west, north twice, east to the Control Room. There are monsters on
the way.

| Test | Try this | You should see |
|---|---|---|
| M1 | In the Smoky Room, `look` at what's there, and try to go `down` | you can't yet, and there's a hint about why |
| M2 | In the Control Room, `look panel`, and `pull` what you were told not to | something starts up somewhere else. Tell us if it was clear what, and where to go |
| M3 | Ride it, both ways. It stops by itself after an hour | nobody gets stuck. With a friend waiting in the Smoky Room or the Pit, they see it start |

## Allies and horses

| Test | Try this | You should see |
|---|---|---|
| A1 | Say yes when somebody asks to join you after a fight | they're listed in `stat`, and take part in your next fight |
| A2 | `give` an ally a weapon, then `ready` it for them; feed them too | they use it, and thank you or complain |
| A3 | Take servants into a fight with `order` and `lurk` | the ones in front take the blows |
| A4 | Lose an ally | you're told how it happened |
| A5 | Buy a lasso at Jake's Stable, on level 5, then find the wild horse in a grassy place on level 1. `attack` it and `lasso` it | it's yours, and you can name it. A sugar cube dropped in the grass might bring it closer |
| A6 | `mount`, ride around, fight from its back, and `dismount` | you're told what the horse is doing, and it doesn't vanish |

## Playing with other people

You need a friend for these, or a second character in a second window. Two
clients on one computer work fine.

| Test | Try this | You should see |
|---|---|---|
| P1 | `say`, `whisper <name>=<message>`, `page <name>=<message>`, `shout`, `pose` and `ooc` | only the right people hear each one |
| P2 | `who` and `whereat`, then `wa #hide` | your friend sees you're on, but not where |
| P3 | `mail <name>=<message>` to somebody who isn't on | they're told about it when they log in, and can answer |
| P4 | Post on the message board (`board`), and answer somebody else's post | the answer is under the right post |
| P5 | `give` things to each other | they leave one pack and turn up in the other |
| P6 | `loot` a friend who has agreed to it | they lose something, you lose some honor |
| P7 | Walk around together for half an hour | you always see each other come and go |

## Guilds and duels

When you make a character, the game says that Civilians are safe from duels,
except with Outlaws. Tell us if that isn't how it turned out.

| Test | Try this | You should see |
|---|---|---|
| G1 | Join a guild while making a character, and another character through Clan / Guild in the Shoppe | the same result both ways. Changing guilds costs silver and honor |
| G2 | Find your guild's headquarters on level 1: the room's name ends in HQ | your own guild gets in, others are turned away |
| G3 | In headquarters, use the chalk board, food locker, item locker, weapons box and bank, two of you at the same time | nothing is lost or doubled |
| G4 | With guildmates in the room, `follow me`, then travel. They need Guild Follow switched on (`follow`) | they come along until you `stay`, or they walk off |
| G5 | Both `ready` a weapon, then `duel <name>` and `duel accept`. Try `duel parry`, `duel bash` and `duel flee` as well as `duel attack` | you can both follow what's happening, and it ends with a clear winner |
| G6 | Hang up in the middle of a duel | the other player isn't left waiting |

## Quests

Some quests aren't written yet, so please don't spend a week on one that
can't be finished. These can be tried:

| Test | Try this | You should see |
|---|---|---|
| Q1 | King Tut, on level 2: find his treasure, and `examine` it before you `get` it | examining it first is the wise thing to do. Taking it carelessly is not |
| Q2 | The Isle of Headhunters, on level 5: beat their chief | a way opens that wasn't there before |
| Q3 | A lady's riddle, and the vial she gives you for the right answer | the vial does you some good when you need it |
| Q4 | On level 6, a tool kit mends a broken spacesuit (with the parts) and a broken communicator | "Using the tools, you repair the spacesuit!", and airless rooms are safe while you have it |
| Q5 | `use` a mended communicator | you beam up to level 6. Now and then it goes wrong, and you land somewhere else |
| Q6 | Find the Fountain of Youth on level 5, and `drink` from it. If you have the lady's vial and it's empty, `use` it there | you feel the difference, and the vial is full again |

**Not finished yet:** the Wraith King, the Copper Key and the Wraith
Master, the Ruby Slippers, the security cards, the radiation suit and Geiger
counter, the Palintar, and drawing Excalibur from its
stone. Since nothing in the game counts the Wraith King as beaten, **nobody
can win the game yet**. You may find the pieces lying around; they just
don't lead anywhere.

## Screens and clients

| Test | Try this | You should see |
|---|---|---|
| C1 | Run the client on Windows or macOS, and play for an hour | nearly all our testing was on Linux, so everything here is news |
| C2 | Get into a fight and watch the text go by | tell us if it's too fast to read. PgUp scrolls back |
| C3 | Play with a narrow window (40 columns), and a very wide one | words aren't cut in half, and tables line up |
| C4 | `prefs`: change your colors and your screen size | the change shows straight away, and is still there after you log in again |
| C5 | Have somebody shout while you're typing a long line | your typing isn't disturbed |
| C6 | Lose your connection: turn off the network in the middle of a fight, then come back | your character is safe, and isn't stuck |
| C8 | Press F1 or Ctrl-O, switch "Echo typed input" on, and restart the client | the setting is remembered, and so are the names you've logged in with. Passwords aren't |
| C9 | Type a line longer than your window, and scroll back with PgUp | the line wraps, and a scrollbar on the right shows where you are |
| C7 | `connect guest` with a client other than ours, such as `simple_client.py` | the game shows a ruler and asks your screen size. Afterwards the text fits your window |

C8 and C9 need a newer client than `client-v1.1`, the one on the Releases
page. Until the next release, run `server/tada_client.py` with Python.

The Commodore 64 and 128 clients aren't ready for testers yet. If you have
a real one and want to help early, tell us.

## A long adventure

| Test | Try this | You should see |
|---|---|---|
| L1 | One evening: make a character, equip them, win three fights, visit the bar, hire somebody, and go to bed at the Inn. Send us the transcript | what was fun, what was dull, and where you nearly gave up |
| L2 | Play the same character for a week, and get to level 3 | tell us how long each level took, and what killed you most |
| L3 | Two or three of you, different classes, for an evening | did everybody have something useful to do? |

## Already on our list

You don't need to report these, but do tell us if one of them stopped you
playing:

- Level 8 has no way in yet, except for staff.
- Text can go by too fast in a fight.
- A few shopkeepers in the game still say "gold". It's silver now.
- The bugs in the [alpha tester bug log](ALPHA_TESTERS.md).
