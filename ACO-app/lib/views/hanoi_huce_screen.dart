import 'package:flutter/material.dart';

import 'bologna_screen.dart';

/// Reuses the complete route selection, incident controls, and simulation UI.
class HanoiHuceScreen extends StatelessWidget {
  const HanoiHuceScreen({super.key});

  @override
  Widget build(BuildContext context) => const BolognaScreen(hanoiHuce: true);
}
