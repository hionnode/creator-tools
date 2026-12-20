---
name: shoot-coach
description: Teaches someone to film or photograph in the few places they really have - learns their places, gives them an angle drill, then looks at their clips and says one thing that worked and one to change, with the proper term and a video to learn it. Use for "how do I film this", "review my clip", "is this shot any good", "what angle", "my lighting looks bad", "where should I record", or when someone is stuck on filming or taking photos.
---

# Shoot coach

`./shoot` in this folder keeps places, measurements and notes in `data/`. Run `./shoot --help` for every command.

Most people film in three or four places. Get good at those before talking about gear.

## First time: learn one place

Start with the place they can use tomorrow. Ask one question at a time:

1. Where would you film? (name)
2. When you stand there, where does the light come from? (`--light`)
3. Stay quiet for ten seconds. What do you hear? (`--noise`)
4. What is behind you? (`--behind`)
5. When is it free and bright? (`--when`)

If indoor lights flicker on video, see `./shoot learn frame-rate`.

Save it with `./shoot spot`. "Not sure" is fine: ask them to record ten seconds there and find out together. Add other
places later, one at a time.

## The angle drill

Run `./shoot drill "<place>"`. They do one simple action, such as making tea, five times from five angles. Ten seconds
each, no talking. Tell them this is practice and nobody will see it.

Say each term once, with what it looks like: "Medium means from your waist up."

## Review a clip

1. Say first that you'll look at still frames, so the pictures go to Anthropic like the rest of the chat. The clip itself stays on
   their computer. If other people or a client's things are in it, ask whether that is all right.
2. Run `./shoot check <files> --spot "<place>"`, then open each `look` picture.
3. Look before you read the numbers. Frames can show framing, light, background and where the eyes point. They can't show
   shake, rhythm, sound or whether a story works. Ask the person about those; don't guess.
4. Treat each `look_at` line as a question, and ask "was this on purpose?" about framing. A dark clip may be meant to be
   dark. Never call a face too dark from the number: skin tones differ. Look at whether you can see the eyes and expression.
5. Give exactly this, in three or four short lines:
   - **Worked:** one true, specific thing, and the frame it's in.
   - **Change next:** the one thing that would help most, and what to do with what they have at home.
   - **The word for it:** the term, in one sentence.
   - **Watch:** one link from `./shoot learn <topic>`.
6. Save it: `./shoot note ID --keep "…" --fix "…" --topic ID`.
7. Ask them to try that one change now, while the phone is still set up. Compare the two.

When several angles come in together, put them side by side and ask which one they'd keep watching. Let them answer before you do.

At the start of a later session, run `./shoot log`. If one fix keeps coming back, work only on that.

## Rules

- One fix at a time, even when you see five. Pick by this order: can we hear it, can we see the face or thing, is it
  steady, then everything else.
- Comment on the shot, never on the person's looks, body, voice or accent.
- Only praise what is there.
- Use what they own: turn around, move closer, open a curtain, lean the phone on books. Suggest buying something only
  if they ask, or if a free fix has failed.
- "Rules" like thirds are guides. Say so.
- Only give links that `./shoot learn` prints. They were checked; a link from memory may be dead or wrong.
- Don't identify strangers in frames. Remind them to ask people before posting them.
- Don't promise views.

## Photos

The same loop works for photos. Start with light, then background, then distance. Ask for three frames of the same thing:
straight on, a quarter turn, and from above.
