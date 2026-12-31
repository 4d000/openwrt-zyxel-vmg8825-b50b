'use strict';
'require baseclass';
'require rpc';

var callVmg8825Status = rpc.declare({
	object: 'vmg8825',
	method: 'status'
});

return baseclass.extend({
	title: _('BCM63138 Hardware & Offload'),

	load: function() {
		return L.resolveDefault(callVmg8825Status(), {});
	},

	render: function(info) {
		var data = L.isObject(info) ? info : {};
		if (!Object.keys(data).length)
			return null;

		var tempStr = null;
		if (typeof data.temp_mc === 'number') {
			tempStr = '%.1f \u00b0C'.format(data.temp_mc / 1000.0);
		}

		var voltStr = null;
		if (typeof data.core_mv === 'number') {
			voltStr = '%d mV (%.3f V)'.format(data.core_mv, data.core_mv / 1000.0);
		}

		var cpuStr = null;
		if (typeof data.cpu_cur_khz === 'number') {
			var curMhz = Math.round(data.cpu_cur_khz / 1000.0);
			var maxMhz = (typeof data.cpu_max_khz === 'number')
				? Math.round(data.cpu_max_khz / 1000.0) : null;
			var parts = [];
			parts.push(maxMhz ? '%d MHz / %d MHz'.format(curMhz, maxMhz) : '%d MHz'.format(curMhz));
			var meta = [];
			if (data.governor)
				meta.push(data.governor);
			if (data.oc_profile) {
				meta.push(data.oc_profile === 'stock'
					? _('Stock 1000 MHz')
					: _('OC %s MHz').format(data.oc_profile));
			}
			if (meta.length)
				parts.push('(' + meta.join(', ') + ')');
			cpuStr = parts.join(' ');
		}

		var hwnatStr = null;
		if (typeof data.hwnat_enabled === 'boolean' || typeof data.hwnat_active === 'number') {
			var state = (data.hwnat_enabled === true)
				? _('Enabled')
				: (data.hwnat_enabled === false ? _('Disabled') : _('Unknown'));
			if (typeof data.hwnat_active === 'number') {
				var stats = ['%d %s'.format(data.hwnat_active, _('active'))];
				if (typeof data.hwnat_added === 'number')
					stats.push('%d %s'.format(data.hwnat_added, _('added')));
				if (typeof data.hwnat_errors === 'number')
					stats.push('%d %s'.format(data.hwnat_errors, _('errors')));
				hwnatStr = '%s \u2014 %s'.format(state, stats.join(', '));
			} else {
				hwnatStr = state;
			}
		}

		var fields = [
			_('SoC Die Temperature'), tempStr,
			_('Core Voltage (1VD)'), voltStr,
			_('CPU Frequency'), cpuStr,
			_('Broadcom Runner HW NAT'), hwnatStr
		];

		if (typeof data.active_bank === 'number') {
			var bankStr = _('Bank %d').format(data.active_bank);
			if (data.active_cferam)
				bankStr += ' (%s)'.format(data.active_cferam);
			fields.push(_('Active NAND Bank'), bankStr);
		}

		var table = E('table', { 'class': 'table' });
		for (var i = 0; i < fields.length; i += 2) {
			table.appendChild(E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td left', 'width': '33%' }, [ fields[i] ]),
				E('td', { 'class': 'td left' }, [ (fields[i + 1] != null) ? fields[i + 1] : '\u2014' ])
			]));
		}

		return table;
	}
});
