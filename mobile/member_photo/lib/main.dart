import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'screens/login_screen.dart';
import 'screens/search_screen.dart';
import 'session.dart';
import 'theme.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
    DeviceOrientation.portraitDown,
  ]);
  runApp(const ShgPhotoApp());
}

class ShgPhotoApp extends StatefulWidget {
  const ShgPhotoApp({super.key});

  @override
  State<ShgPhotoApp> createState() => _ShgPhotoAppState();
}

class _ShgPhotoAppState extends State<ShgPhotoApp> {
  late final SessionController _session = SessionController();

  @override
  void initState() {
    super.initState();
    _session.bootstrap();
  }

  @override
  void dispose() {
    _session.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _session,
      builder: (context, _) {
        return MaterialApp(
          title: 'SHG Photos',
          debugShowCheckedModeBanner: false,
          theme: buildShgTheme(_session.brand),
          builder: (context, child) {
            final reduce = MediaQuery.disableAnimationsOf(context);
            if (!reduce) return child ?? const SizedBox.shrink();
            return MediaQuery(
              data: MediaQuery.of(context).copyWith(disableAnimations: true),
              child: child ?? const SizedBox.shrink(),
            );
          },
          home: !_session.ready
              ? const Scaffold(
                  body: Center(child: CircularProgressIndicator()),
                )
              : _session.isLoggedIn
                  ? SearchScreen(session: _session)
                  : LoginScreen(session: _session),
        );
      },
    );
  }
}
