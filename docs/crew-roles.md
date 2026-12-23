# Crew roles and what GT7 allows

The race-day crew and the limits of GT7 as the league team describes them. Every
desk feature, simulation scenario and film flow must fit this. A flow that is not
covered here is a question to the team, not a design decision.

## GT7 sets the limits

GT7 offers very few ways to intervene in a running session, so Race Control's means
are limited. The tool does not add control GT7 does not have. It unifies and
simplifies the many manual steps of an event.

- GT7 lobbies are peer to peer, not hosted on a server.
- Once the host starts a session, nothing in it can change. GT7 ends the session
  itself and everyone returns to the lobby main screen.
- A driver with a disconnect (DC) can not join the running session again.
- No race starts from the box, in any mode. Where cars wait in the box (a stint change, a DC
  rejoin, an endurance restart), every car starts the race and comes in at the end of lap 1.

## Roles

**Lobby host.** Creates the lobby and sets it up by the league and event rules.
Waits until every driver joined, then starts the race or the qualifying.

**Drivers.** Join the lobby once it opens, pick their car for the event and join
the session.

**Race Control.** Several people. One of them is always in the GT7 lobby in
spectate mode to follow the race, usually the lobby host. Others can follow by
screenshare. They mainly talk to the teams on the league's Discord server, handle
DC rejoins and race lap calculations, and answer the teams' and drivers' questions.

**Commentator.** In the GT7 lobby in spectate mode. Drives the spectate cameras to
the interesting battles and moments on track. Depending on the league they also
see the in-game telemetry of the car they have selected.

**Stream director.** Coordinates the broadcast, keeps the commentator feeds clean
and switches the scenes. Usually not in the GT7 lobby.

**Producer.** Provides the hardware and the network and sets the event up in the
Control Center. Often also the stream director, but not necessarily.

## A lost commentator stream

There is no fixed procedure, it depends on the situation. Usually the crew first waits for the
commentator to get the stream running again, and the broadcast has no picture for that time.
If that fails, they may get another commentator into the lobby and enter that stream's link.

## Practice, qualifying and race in one event

In a standard league race the three sessions run one after another in one stream and one event.
The director switches race and qualifying mode in the panel between the GT7 sessions.

## Red flag and restart

A red flag is at the discretion of Race Control and the league. A lobby crash is
one reason: every sender stops at once. Others are a mass crash with many damaged
cars or a car stuck at the start, where every car keeps sending.

After a lobby crash the host opens a new lobby with the grid of before the red flag
and starts the race. Without a lobby crash the host ends the race and starts a new session. How the race goes on from there is specific to the league and
the event. In an endurance race every car drives lap 1 back into the box, never a
car waiting in the box at lap 0. Race Control sets the restart lobby's lap count by
hand and releases the cars by the league rule.

A single-lobby race can restart differently, for example as a new start of the race
or with a manual formation lap. Ask the team before modelling one.

Only teams that had a DC and are not retired come back in the restart lobby. A
retired team never returns.
