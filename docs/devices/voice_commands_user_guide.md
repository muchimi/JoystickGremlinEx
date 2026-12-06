# Voice Commands User Guide

GEX supports AI enabled voice recognition.  Use a spoken phrase as an input in a GremlinEx (GEX) profile. A phrase such as “check comms” can play a confirmation sound, send a game shortcut, or run a sequence. GEX recognizes speech locally with a Whisper model. The first download for each model needs an Internet connection. GEX transcribes English using the [open-source Whisper engine](https://github.com/openai/whisper). Start with the default **base** model. If recognition is still unreliable with clear audio, try **medium**, which needs a larger download.

The model does not need to be trained, but does require a way to capture clear, articulated audio through a microphone.  GEX provides automatic support for noise cancellation and automatic boost, however very poor audio signals will result in poor recognition results.  A good quality microphone and minimal background noise is recommended for this purpose.

## Enable Voice and add your first command

1. Open a profile and stop it while you edit. In **Options → Modules**, enable **Voice**. If the **Voice** tab is missing after applying the change, restart GEX.

    ![Voice tab toolbar showing the Recognition Options and Add buttons](../assets/voice-tab-controls.png)

2. In the **Voice** tab, click **Add**. Enter `check comms | radio check` in **Voice Command(s)** and click **OK**. Both phrases trigger the same input. GEX ignores punctuation and letter case. Use distinct phrases for different inputs.

    ![Voice Input Editor showing check comms and radio check separated by a vertical bar](../assets/voice-input-editor.png)

3. Select the new Voice input and add a **Basic** container with a **Play Sound/TTS** action. Choose **Audio file** and select a short WAV, such as `click2.wav` from the installed `_internal\sounds` folder. Use the preview control to check playback. Enable **Execute on press** and clear **Execute on release** so the sound plays once per command. [Play Sound/TTS setup](../actions/play_sound_user_guide.md#create-your-first-sound-mapping)

## Set up your microphone and push-to-talk

1. In Windows sound settings, set the microphone you want to use as the default **Input** device. In GEX, open **Voice → Recognition Options** and leave the microphone selector on **Default device**.
2. Start with the **base** voice model. Click **Monitor Input**, speak at your normal volume, and check that the level meter moves. Let the download complete if GEX prompts you. Click **Monitor Input** again to stop the check. The monitor checks the audio level. The command itself is tested with the profile active.
3. Set **Activation Mode** to **Press to Listen**. Under **Latched Input**, choose **Keyboard/Mouse** and use **Listen** to capture an unused key, or choose **Joystick Button** and select a button on your controller.
4. Enable the optional **on PTT** and **on recognition** sounds to hear when listening changes and when GEX matches a command. Click **OK** and save the profile.

![Voice Recognition Options showing the microphone meter, Monitor Input button, base model, and Press to Listen with F8 as the sample key](../assets/voice-recognition-options.png)

## Test a command

1. Activate the profile. Hold your push-to-talk control and say “check comms” clearly.
2. Leave a short pause after the phrase before releasing the control so GEX can detect the end of speech. The confirmation WAV should play once. Try “radio check” to verify that the alternate phrase works too.
3. Once the audio test works, add or replace the action on that same Voice input. To send a game shortcut, use **Map to Keyboard/Mouse Ex**, select the key combination from your game’s controls, and use **Pulse Single** with **Execute on press**. Test with the game focused or configure the action to target the game’s process. [Send one shortcut](../actions/keyboard_ex_user_guide.md#send-one-shortcut) · [Target a process](../actions/keyboard_ex_user_guide.md#target-a-process)

A recognized phrase acts like a brief button press followed by an automatic release, about a quarter of a second later. Use an action’s pulse, toggle, or sequence when the output needs different timing.

## Choose when GEX listens

| Activation mode | When to use it |
| --- | --- |
| **Press to Listen** | Hold the assigned control while saying a command. This makes it easy to keep ordinary conversation separate from commands. |
| **Press to Suspend** | GEX listens while the assigned control is released. Assign the same control you hold to speak in voice chat so you can mute recognition during chat. |
| **Always On** | Listening can start inactive when you activate the profile. Press the assigned **Latched Input** once or run a **Control** action set to **Enable Voice Recognition**. You can then say commands without holding a control. To listen immediately when the profile starts, use **Press to Suspend** and leave its assigned control released. |
| **Toggle** | Switch between listening and paused with a press. If **Latched Input** is hidden in Toggle mode, add a **Control** action to a physical button and choose **Toggle Voice Recognition**. |
| **Off** | Leave recognition inactive until you enable it manually with a **Control** action. Use **Enable Voice Recognition** and **Disable Voice Recognition** for separate controls. |

The **Latched Input** selector supports keyboard/mouse controls, joystick buttons, joystick hats, and profile states. It controls when GEX listens. The actions that run after a match belong on the command in the **Voice** tab.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The Voice tab is missing | Enable **Voice** under **Options → Modules**, restart GEX, and remove any `/no-voice` launch option. [Command-line options](../command_line.md) |
| The level meter stays still or **Monitor Input** stops immediately | Check the Windows default input device and microphone access for desktop apps. Add at least one Voice command before monitoring and wait for the model download to finish. |
| The microphone works, but the phrase never triggers | Make sure the profile is active and check how to start listening in your [activation mode](#choose-when-gex-listens). For **Press to Listen**, hold the control through the end of the phrase and the short pause after it. Check `system.log` in the GEX profile folder for **Recognized words** and **Command trigger!** entries. Use what GEX consistently hears to refine the phrase. |
| The recognition cue plays, but nothing happens | Check that the Voice input has an enabled action in a complete container and that any conditions are met. Test the sound output or game shortcut separately. |
| Another phrase fires or chat triggers a command | Use phrases with distinct words, shorten the list of alternatives, or switch to **Press to Listen**. |
| A different model still seems to be in use | Save the model selection and restart GEX. The selected model loads when recognition starts. |

For spoken confirmations after a match, use **Play Sound/TTS**. The microphone and recognition settings govern which commands GEX hears. The playback action controls the spoken response. [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md)
