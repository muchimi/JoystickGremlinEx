# Quick start: Capture and map a keyboard input

Capture **F9** as a profile input and make it type a single test character. Test in a blank text editor before changing the output to a game shortcut.

1. Stop the profile and select its edit mode. Open the **Keyboard/Mouse** input tab and click **Add**.
2. Click **Listen (multi)**, then press and release **F9**. Finish the capture with **OK** and confirm the selected key in the keyboard dialog. The new **F9** row is the trigger for this mapping.

    ![Keyboard input dialog with F9 selected and the Listen (multi) control available](../assets/quick-start-capture-keyboard.png)

3. Select the **F9** row, add a **Basic** container, and add **Map to Keyboard/Mouse Ex**. In the action’s own key picker, choose **A**. The key in the action is what GEX sends when the input fires.
4. Choose **Pulse Single**. Enable **Execute on press** and clear **Execute on release**. Leave the process target blank for the text-editor test.
5. Save and activate the profile, focus a blank text editor, and tap **F9** once. Check that a single **a** appears. If it fires twice, check both the action’s execution settings and other mappings on the same input.

![Map to Keyboard/Mouse Ex showing the Pulse Single mode and press and release settings](../assets/keyboard_ex_pulse_single.png)

For the game setup, select the actual shortcut in the output action and use a different trigger key or chord. Use **Listen (multi)** to capture chords. A physical trigger may also reach an application that already uses that key, so choose a trigger that is unused there. [Record an output chord](../actions/keyboard_ex_user_guide.md#record-a-shortcut) · [Target a process](../actions/keyboard_ex_user_guide.md#target-a-process)
