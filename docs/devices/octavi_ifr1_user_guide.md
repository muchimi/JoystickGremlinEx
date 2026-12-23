# Octavi IFR1 inputs

The IFR1 tab provides panel buttons, a knob press and separate inputs for each direction of the inner and outer knobs. Use these rows to assign simulator commands in the current edit mode.

## Map a radio tuning knob

1. Connect the IFR1, enable **Octavi** under **Options → Modules** and restart if prompted.
2. Stop the profile, open the Octavi device tab and select the edit mode for the radio.
3. Add a **Basic** container to the inner knob increase input. Assign the simulator’s fine frequency increase command. Map the opposite direction to fine decrease.
4. Map the two outer knob directions to coarse increase and decrease. Assign **Knob press** separately if you want a push action.
5. Activate the profile. Turn each ring one detent in each direction and verify the frequency step. Test the push action without turning the ring.

Use [SimConnect](../actions/map_to_simconnect_user_guide.md) for supported Microsoft Flight Simulator events or [keyboard shortcuts](../actions/keyboard_ex_user_guide.md) for commands assigned in the game. To change a panel LED or hardware mode, use [Map to Octavi IFR1](../actions.md#map-to-octavi-ifr1).
