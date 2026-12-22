import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:osmium_mobile/core/models/device_identity.dart';
import 'package:osmium_mobile/core/theme/osmium_theme.dart';
import 'package:osmium_mobile/services/session/phone_host.dart';
import 'package:osmium_mobile/state/app_controller.dart';
import 'package:osmium_mobile/ui/shared/miuix_dialogs.dart';
import 'package:osmium_mobile/ui/shared/osmium_ui_kit.dart';

/// "Allow this phone to be controlled" on Android, "to be viewed" on iPhone; shown on the connect tab.
class PhoneHostCard extends ConsumerWidget {
  const PhoneHostCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final host = ref.watch(phoneHostProvider);
    final deviceId = ref.watch(appControllerProvider.select((app) => app.identity.deviceId));
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final isZh = Localizations.localeOf(context).languageCode == 'zh';
    String text(String zh, String en) => isZh ? zh : en;
    TextStyle style(double size, Color color, [FontWeight weight = FontWeight.w400]) => TextStyle(
      fontFamily: OsmiumTheme.fontFamily, fontSize: size, height: 1.45, fontWeight: weight, color: color);
    final secondary = OsmiumColors.textSecondary(isDark);
    final controller = host.controllerName;
    // Apple lets no app act on the screen of an iPhone.
    final canOperate = !Platform.isIOS;

    Future<void> toggle(bool value) async {
      if (!await host.setEnabled(value) && context.mounted) {
        showMiuixToast(context, canOperate
            ? text('需要允许录制屏幕才能被控制', 'Allow screen recording to be controlled')
            : text('屏幕共享没有开始，请点“开始直播”', 'Screen sharing did not start. Tap “Start Broadcast”'));
      }
    }

    void copy() {
      Clipboard.setData(ClipboardData(text: text(
        '设备ID：${DeviceIdentity.formatDeviceId(deviceId)}\n临时密码：${host.accessCode}',
        'Device ID: ${DeviceIdentity.formatDeviceId(deviceId)}\nTemporary code: ${host.accessCode}',
      )));
      showMiuixToast(context, text('已复制设备ID和临时密码', 'Device ID and temporary code copied'));
    }

    Widget value(String label, String content) => Expanded(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: style(12.5, secondary)),
          const SizedBox(height: 2),
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(content, style: OsmiumTheme.monoStyle(
              fontSize: 19, fontWeight: FontWeight.w600, letterSpacing: 0.5,
              color: OsmiumColors.textPrimary(isDark))),
          ),
        ],
      ),
    );

    Widget link(String label, VoidCallback onPressed) => TextButton(
      onPressed: onPressed,
      style: TextButton.styleFrom(
        padding: const EdgeInsets.symmetric(horizontal: 4),
        foregroundColor: OsmiumColors.brand(isDark)),
      child: Text(label, style: style(14, OsmiumColors.brand(isDark), FontWeight.w500)),
    );

    return MobileCard(
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(canOperate
                            ? text('允许控制本机', 'Let others control this phone')
                            : text('允许观看本机屏幕', 'Let others view this screen'),
                        style: style(16, OsmiumColors.textPrimary(isDark), FontWeight.w600)),
                    const SizedBox(height: 2),
                    Text(
                      host.enabled
                          ? text('同账号的设备可以直接连接，其他人需要临时密码和你的同意。',
                              'Devices on your account connect directly. Others need the temporary code and your approval.')
                          : canOperate
                          ? text('打开后，可以用电脑或另一部手机控制这部手机。',
                              'Turn on to control this phone from a computer or another phone.')
                          : text('打开后点“开始直播”，就能在电脑或另一部手机上看到这部手机的屏幕。只能看，不能操作。',
                              'Turn on and tap “Start Broadcast” to see this screen on a computer or another phone. '
                                  'Others can watch but not operate it.'),
                      style: style(13, secondary),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              MobileSwitch(value: host.enabled, onChanged: host.starting ? null : toggle),
            ],
          ),
          if (host.enabled) ...[
            const SizedBox(height: 16),
            Row(
              children: [
                value(text('设备ID', 'Device ID'), DeviceIdentity.formatDeviceId(deviceId)),
                const SizedBox(width: 12),
                value(text('临时密码', 'Temporary code'), host.accessCode),
              ],
            ),
            Wrap(
              spacing: 12,
              children: [
                link(text('复制', 'Copy'), copy),
                link(text('换一个密码', 'New code'), host.renewCode),
              ],
            ),
            if (canOperate && !host.inputEnabled) ...[
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
                decoration: BoxDecoration(
                  color: OsmiumColors.warnBg(isDark), borderRadius: BorderRadius.circular(10)),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      text('现在只能观看，不能操作。要允许点击和输入，请在无障碍设置里打开“Deskvia 远程操控”。'
                              '如果开关是灰色的，先到应用信息右上角菜单选择“允许受限制的设置”。',
                          'Others can only watch for now. To allow taps and typing, turn on “Deskvia remote control” '
                              'in Accessibility settings. If the switch is greyed out, open App info, tap the menu '
                              'at the top right and choose “Allow restricted settings” first.'),
                      style: style(13, OsmiumColors.warnFg(isDark)),
                    ),
                    Wrap(
                      spacing: 12,
                      children: [
                        link(text('打开无障碍设置', 'Open Accessibility'), host.openInputSettings),
                        link(text('打开应用信息', 'Open App info'), host.openAppSettings),
                      ],
                    ),
                  ],
                ),
              ),
            ],
            if (controller != null)
              Row(
                children: [
                  Expanded(
                    child: Text(canOperate
                            ? text('$controller 正在控制本机', '$controller is controlling this phone')
                            : text('$controller 正在观看本机屏幕', '$controller is viewing this screen'),
                        style: style(14, OsmiumColors.onlineFg(isDark), FontWeight.w500)),
                  ),
                  link(text('断开连接', 'Disconnect'), host.disconnect),
                ],
              ),
          ],
        ],
      ),
    );
  }
}
